"""FastAPI application for MarginIQ — Dynamic Pricing & Margin Optimizer."""

from __future__ import annotations

import csv
import io
import sqlite3
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from backend.config import CURRENCY_SYMBOL, DEFAULT_STRATEGY, FRONTEND_DIR, STRATEGY_PROFILES
from backend.db import get_conn, init_db
from backend.pricing_engine import (
    build_profit_curve,
    compute_competitor_stats,
    compute_recent_daily_velocity,
    effective_unit_cost,
    gross_margin_pct,
    min_allowed_price,
    simulate_custom_price,
)
from backend.schemas import (
    BulkDecisionRequest,
    CompetitorPriceInput,
    ProductCreate,
    RecommendationDecision,
    RunEngineRequest,
    SimulateRequest,
)
from backend.seed import seed_database


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    seed_database(force=False)
    yield


app = FastAPI(
    title="MarginIQ API",
    description="Dynamic Pricing & Margin Optimizer powered by hybrid rules and log-log OLS demand elasticity.",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _fetch_sales(conn: sqlite3.Connection, product_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM sales_history WHERE product_id = ? ORDER BY sale_date",
        (product_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def _fetch_competitors(conn: sqlite3.Connection, product_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM competitor_prices WHERE product_id = ? ORDER BY price ASC",
        (product_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def _enrich_product(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    prod = dict(row)
    sales = _fetch_sales(conn, prod["id"])
    comps = _fetch_competitors(conn, prod["id"])
    velocity = compute_recent_daily_velocity(sales, lookback=30)
    days_of_supply = round(prod["stock_qty"] / velocity, 1) if velocity > 0 else 999.0
    comp_stats = compute_competitor_stats(comps)
    eff_cost = effective_unit_cost(prod["cost_price"], prod["shipping_cost"], prod["platform_fee_pct"], prod["current_price"])
    margin = gross_margin_pct(prod["cost_price"], prod["shipping_cost"], prod["platform_fee_pct"], prod["current_price"]) * 100.0
    floor_p = min_allowed_price(prod["cost_price"], prod["shipping_cost"], prod["platform_fee_pct"], prod["min_margin_pct"], prod["mrp"])

    comp_median = comp_stats["median"]
    comp_gap_pct = (
        round((prod["current_price"] - comp_median) / comp_median * 100.0, 1)
        if comp_median and comp_median > 0
        else None
    )

    last_30_sales = sales[-30:]
    rev_30d = sum(float(r["units_sold"]) * float(r["unit_price"]) for r in last_30_sales)
    profit_30d = sum(
        float(r["units_sold"])
        * (
            float(r["unit_price"])
            - effective_unit_cost(prod["cost_price"], prod["shipping_cost"], prod["platform_fee_pct"], float(r["unit_price"]))
        )
        for r in last_30_sales
    )

    # Latest pending recommendation if any
    rec_row = conn.execute(
        "SELECT id, suggested_price, expected_profit_delta, signal_type, confidence FROM price_recommendations WHERE product_id = ? AND status = 'pending' ORDER BY id DESC LIMIT 1",
        (prod["id"],),
    ).fetchone()

    status = "healthy"
    if margin < prod["min_margin_pct"] * 100.0:
        status = "margin_risk"
    elif prod["stock_qty"] <= prod["reorder_point"] or days_of_supply < 10:
        status = "low_stock"
    elif days_of_supply > 50:
        status = "overstock"
    elif comp_gap_pct is not None and comp_gap_pct > 5.0:
        status = "undercut"

    return {
        **prod,
        "effective_cost": round(eff_cost, 2),
        "margin_pct": round(margin, 2),
        "floor_price": floor_p,
        "daily_velocity": velocity,
        "days_of_supply": days_of_supply,
        "revenue_30d": round(rev_30d, 2),
        "profit_30d": round(profit_30d, 2),
        "competitor_min": comp_stats["min"],
        "competitor_median": comp_median,
        "competitor_max": comp_stats["max"],
        "competitor_count": comp_stats["count"],
        "competitor_gap_pct": comp_gap_pct,
        "health_status": status,
        "pending_recommendation": dict(rec_row) if rec_row else None,
    }


@app.get("/api/health")
def health_check() -> dict[str, Any]:
    return {"status": "ok", "service": "margin-iq"}


@app.get("/api/meta")
def get_meta() -> dict[str, Any]:
    return {
        "currency": CURRENCY_SYMBOL,
        "default_strategy": DEFAULT_STRATEGY,
        "strategies": [
            {"id": key, "label": val["label"], "description": val["description"]}
            for key, val in STRATEGY_PROFILES.items()
        ],
    }


@app.get("/api/overview")
def get_overview() -> dict[str, Any]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM products ORDER BY category, name").fetchall()
        enriched = [_enrich_product(conn, r) for r in rows]

        total_rev_30d = sum(p["revenue_30d"] for p in enriched)
        total_profit_30d = sum(p["profit_30d"] for p in enriched)
        avg_margin_pct = (total_profit_30d / total_rev_30d * 100.0) if total_rev_30d > 0 else 0.0

        undercut_count = sum(1 for p in enriched if p["competitor_gap_pct"] is not None and p["competitor_gap_pct"] > 5.0)
        overstock_count = sum(1 for p in enriched if p["days_of_supply"] > 50)
        low_stock_count = sum(1 for p in enriched if p["days_of_supply"] < 10)
        margin_risk_count = sum(1 for p in enriched if p["margin_pct"] < p["min_margin_pct"] * 100.0)

        pending_recs = [
            dict(r)
            for r in conn.execute(
                """
                SELECT r.*, p.sku, p.name, p.category
                FROM price_recommendations r
                JOIN products p ON p.id = r.product_id
                WHERE r.status = 'pending'
                ORDER BY r.expected_profit_delta DESC
                """
            ).fetchall()
        ]
        pending_profit_lift = sum(max(0.0, float(r["expected_profit_delta"])) for r in pending_recs)
        pending_net_lift = sum(float(r["expected_profit_delta"]) for r in pending_recs)

        # Category rollup
        cat_map: dict[str, dict[str, float]] = {}
        for p in enriched:
            c = p["category"]
            if c not in cat_map:
                cat_map[c] = {
                    "revenue": 0.0,
                    "profit": 0.0,
                    "target_margin_sum": 0.0,
                    "count": 0,
                    "undercut": 0,
                }
            cat_map[c]["revenue"] += p["revenue_30d"]
            cat_map[c]["profit"] += p["profit_30d"]
            cat_map[c]["target_margin_sum"] += p["target_margin_pct"] * 100.0
            cat_map[c]["count"] += 1
            if p["competitor_gap_pct"] is not None and p["competitor_gap_pct"] > 5.0:
                cat_map[c]["undercut"] += 1

        categories = []
        for cat, d in sorted(cat_map.items()):
            actual_m = (d["profit"] / d["revenue"] * 100.0) if d["revenue"] > 0 else 0.0
            categories.append(
                {
                    "category": cat,
                    "sku_count": int(d["count"]),
                    "revenue_30d": round(d["revenue"], 2),
                    "profit_30d": round(d["profit"], 2),
                    "margin_pct": round(actual_m, 2),
                    "target_margin_pct": round(d["target_margin_sum"] / max(1, d["count"]), 2),
                    "undercut_count": int(d["undercut"]),
                }
            )

        # 30-day daily revenue & gross profit trend across catalog
        trend_rows = conn.execute(
            """
            SELECT s.sale_date,
                   SUM(s.units_sold * s.unit_price) AS revenue,
                   SUM(s.units_sold * (s.unit_price - p.cost_price - p.shipping_cost - s.unit_price * p.platform_fee_pct)) AS profit,
                   SUM(s.units_sold) AS units
            FROM sales_history s
            JOIN products p ON p.id = s.product_id
            GROUP BY s.sale_date
            ORDER BY s.sale_date DESC
            LIMIT 30
            """
        ).fetchall()
        daily_trend = [
            {
                "date": r["sale_date"],
                "revenue": round(float(r["revenue"] or 0), 2),
                "profit": round(float(r["profit"] or 0), 2),
                "units": int(r["units"] or 0),
                "margin_pct": round((float(r["profit"] or 0) / float(r["revenue"])) * 100.0, 2)
                if float(r["revenue"] or 0) > 0
                else 0.0,
            }
            for r in reversed(trend_rows)
        ]

        # Opportunity scatter data
        opportunities = [
            {
                "product_id": p["id"],
                "sku": p["sku"],
                "name": p["name"],
                "category": p["category"],
                "margin_pct": p["margin_pct"],
                "competitor_gap_pct": p["competitor_gap_pct"] if p["competitor_gap_pct"] is not None else 0.0,
                "days_of_supply": min(p["days_of_supply"], 120.0),
                "profit_30d": p["profit_30d"],
                "health_status": p["health_status"],
            }
            for p in enriched
        ]

        return {
            "kpis": {
                "sku_count": len(enriched),
                "revenue_30d": round(total_rev_30d, 2),
                "profit_30d": round(total_profit_30d, 2),
                "avg_margin_pct": round(avg_margin_pct, 2),
                "pending_count": len(pending_recs),
                "pending_profit_lift": round(pending_profit_lift, 2),
                "pending_net_lift": round(pending_net_lift, 2),
                "undercut_count": undercut_count,
                "overstock_count": overstock_count,
                "low_stock_count": low_stock_count,
                "margin_risk_count": margin_risk_count,
            },
            "categories": categories,
            "daily_trend": daily_trend,
            "opportunities": opportunities,
            "top_recommendations": pending_recs[:6],
        }


@app.get("/api/products")
def list_products(
    search: str = Query("", max_length=100),
    category: str = Query("", max_length=60),
    status: str = Query("", max_length=30),
) -> dict[str, Any]:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM products ORDER BY id").fetchall()
        enriched = [_enrich_product(conn, r) for r in rows]

        if category:
            enriched = [p for p in enriched if p["category"].lower() == category.lower()]
        if status:
            enriched = [p for p in enriched if p["health_status"] == status]
        if search.strip():
            q = search.strip().lower()
            enriched = [p for p in enriched if q in p["sku"].lower() or q in p["name"].lower() or q in p["category"].lower()]

        categories = sorted({r["category"] for r in rows})
        return {"items": enriched, "total": len(enriched), "categories": categories}


@app.post("/api/products", status_code=201)
def create_product(payload: ProductCreate) -> dict[str, Any]:
    with get_conn() as conn:
        try:
            cur = conn.execute(
                """
                INSERT INTO products (
                    sku, name, category, cost_price, platform_fee_pct, shipping_cost,
                    current_price, mrp, min_margin_pct, target_margin_pct,
                    stock_qty, reorder_point
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.sku.strip().upper(),
                    payload.name.strip(),
                    payload.category.strip(),
                    payload.cost_price,
                    payload.platform_fee_pct,
                    payload.shipping_cost,
                    payload.current_price,
                    payload.mrp,
                    payload.min_margin_pct,
                    payload.target_margin_pct,
                    payload.stock_qty,
                    payload.reorder_point,
                ),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail=f"SKU '{payload.sku}' already exists.") from exc

        row = conn.execute("SELECT * FROM products WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _enrich_product(conn, row)


@app.post("/api/products/{product_id}/competitors", status_code=201)
def add_competitor_price(product_id: int, payload: CompetitorPriceInput) -> dict[str, Any]:
    with get_conn() as conn:
        prod = conn.execute("SELECT id FROM products WHERE id = ?", (product_id,)).fetchone()
        if not prod:
            raise HTTPException(status_code=404, detail="Product not found.")
        conn.execute(
            "INSERT INTO competitor_prices (product_id, competitor_name, price, in_stock) VALUES (?, ?, ?, ?)",
            (product_id, payload.competitor_name.strip(), payload.price, 1 if payload.in_stock else 0),
        )
        return {"competitors": _fetch_competitors(conn, product_id)}


@app.post("/api/products/{product_id}/price")
def update_product_price(product_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    """Update a single SKU's live price directly from the What-If Simulator and log it."""
    try:
        new_price = float(payload["price"])
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Valid numeric 'price' is required.") from exc
    if new_price <= 0:
        raise HTTPException(status_code=400, detail="Price must be greater than zero.")

    changed_by = str(payload.get("changed_by") or "Pricing Manager")[:80]
    reason = str(payload.get("reason") or "Applied from What-If Simulator")[:240]

    with get_conn() as conn:
        prod = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        if not prod:
            raise HTTPException(status_code=404, detail="Product not found.")
        if new_price > float(prod["mrp"]):
            raise HTTPException(status_code=400, detail=f"Price cannot exceed MRP (₹{prod['mrp']:,.0f}).")

        old_p = float(prod["current_price"])
        old_m = gross_margin_pct(prod["cost_price"], prod["shipping_cost"], prod["platform_fee_pct"], old_p) * 100.0
        new_m = gross_margin_pct(prod["cost_price"], prod["shipping_cost"], prod["platform_fee_pct"], new_price) * 100.0
        chg_pct = ((new_price - old_p) / old_p * 100.0) if old_p > 0 else 0.0

        conn.execute(
            "UPDATE products SET current_price = ?, updated_at = datetime('now') WHERE id = ?",
            (new_price, product_id),
        )
        conn.execute(
            """
            UPDATE price_recommendations
            SET status = 'overridden', applied_price = ?, decided_at = datetime('now')
            WHERE product_id = ? AND status = 'pending'
            """,
            (new_price, product_id),
        )
        conn.execute(
            """
            INSERT INTO price_audit_log (
                product_id, sku, product_name, old_price, new_price, change_pct,
                old_margin_pct, new_margin_pct, action, changed_by, reason
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                prod["id"], prod["sku"], prod["name"], old_p, new_price,
                round(chg_pct, 2), round(old_m, 2), round(new_m, 2),
                "overridden", changed_by, reason,
            ),
        )
        updated = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        return _enrich_product(conn, updated)


@app.post("/api/products/import")
async def import_products_csv(file: UploadFile = File(...)) -> dict[str, Any]:
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Please upload a valid .csv file.")

    raw = await file.read()
    text = raw.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    required = {"sku", "name", "category", "cost_price", "current_price", "mrp"}
    if not reader.fieldnames or not required.issubset({f.strip().lower() for f in reader.fieldnames}):
        raise HTTPException(
            status_code=400,
            detail=f"CSV must contain columns: {', '.join(sorted(required))}",
        )

    inserted = 0
    updated = 0
    errors: list[str] = []

    with get_conn() as conn:
        for line_no, raw_row in enumerate(reader, start=2):
            row = {k.strip().lower(): (v or "").strip() for k, v in raw_row.items() if k}
            try:
                sku = row["sku"].upper()
                cost_price = float(row["cost_price"])
                current_price = float(row["current_price"])
                mrp = float(row["mrp"])
                fee_pct = float(row.get("platform_fee_pct") or 0.12)
                shipping = float(row.get("shipping_cost") or 40.0)
                min_margin = float(row.get("min_margin_pct") or 0.16)
                target_margin = float(row.get("target_margin_pct") or 0.30)
                stock_qty = int(float(row.get("stock_qty") or 50))
                reorder_point = int(float(row.get("reorder_point") or 20))
                if not sku or cost_price <= 0 or current_price <= 0 or mrp < cost_price:
                    raise ValueError("Invalid price/SKU bounds.")

                existing = conn.execute("SELECT id FROM products WHERE sku = ?", (sku,)).fetchone()
                if existing:
                    conn.execute(
                        """
                        UPDATE products
                        SET name = ?, category = ?, cost_price = ?, platform_fee_pct = ?,
                            shipping_cost = ?, current_price = ?, mrp = ?, min_margin_pct = ?,
                            target_margin_pct = ?, stock_qty = ?, reorder_point = ?, updated_at = datetime('now')
                        WHERE id = ?
                        """,
                        (
                            row["name"], row["category"], cost_price, fee_pct,
                            shipping, current_price, mrp, min_margin,
                            target_margin, stock_qty, reorder_point, existing["id"],
                        ),
                    )
                    updated += 1
                else:
                    conn.execute(
                        """
                        INSERT INTO products (
                            sku, name, category, cost_price, platform_fee_pct, shipping_cost,
                            current_price, mrp, min_margin_pct, target_margin_pct, stock_qty, reorder_point
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            sku, row["name"], row["category"], cost_price, fee_pct,
                            shipping, current_price, mrp, min_margin, target_margin,
                            stock_qty, reorder_point,
                        ),
                    )
                    inserted += 1
            except Exception as exc:
                errors.append(f"Row {line_no}: {exc}")

    return {"inserted": inserted, "updated": updated, "errors": errors[:15]}


@app.get("/api/products/{product_id}")
def get_product_detail(product_id: int, strategy: str = Query(DEFAULT_STRATEGY)) -> dict[str, Any]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Product not found.")
        enriched = _enrich_product(conn, row)
        sales = _fetch_sales(conn, product_id)
        comps = _fetch_competitors(conn, product_id)
        analysis = build_profit_curve(dict(row), sales, comps, strategy=strategy)
        return {
            "product": enriched,
            "sales_history": sales[-60:],
            "competitors": comps,
            "analysis": analysis,
        }


@app.get("/api/recommendations")
def list_recommendations(
    status: str = Query("pending"),
    signal: str = Query(""),
) -> dict[str, Any]:
    with get_conn() as conn:
        clauses: list[str] = []
        params: list[Any] = []
        if status and status != "all":
            clauses.append("r.status = ?")
            params.append(status)
        if signal:
            clauses.append("r.signal_type = ?")
            params.append(signal)

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"""
            SELECT r.*, p.sku, p.name, p.category, p.stock_qty, p.cost_price,
                   p.shipping_cost, p.platform_fee_pct, p.mrp
            FROM price_recommendations r
            JOIN products p ON p.id = r.product_id
            {where}
            ORDER BY CASE r.status WHEN 'pending' THEN 0 ELSE 1 END, r.expected_profit_delta DESC
            """,
            params,
        ).fetchall()

        counts = {
            r["status"]: int(r["cnt"])
            for r in conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM price_recommendations GROUP BY status"
            ).fetchall()
        }
        items = [dict(r) for r in rows]
        return {"items": items, "total": len(items), "counts": counts}


@app.post("/api/recommendations/run")
def run_pricing_engine(payload: RunEngineRequest) -> dict[str, Any]:
    strategy = payload.strategy if payload.strategy in STRATEGY_PROFILES else DEFAULT_STRATEGY
    created = 0
    total_profit_lift = 0.0

    with get_conn() as conn:
        # Clear unreviewed pending queue so fresh strategy run replaces stale proposals cleanly.
        conn.execute("DELETE FROM price_recommendations WHERE status = 'pending'")
        products = [dict(r) for r in conn.execute("SELECT * FROM products ORDER BY id").fetchall()]

        for prod in products:
            sales = _fetch_sales(conn, prod["id"])
            comps = _fetch_competitors(conn, prod["id"])
            analysis = build_profit_curve(prod, sales, comps, strategy=strategy)

            # Skip micro-tweaks under ₹1 unless the SKU is currently below margin floor.
            if abs(analysis["suggested"]["price"] - prod["current_price"]) < 1.0 and analysis["signal_type"] != "margin_floor":
                continue

            conn.execute(
                """
                INSERT INTO price_recommendations (
                    product_id, strategy, current_price, suggested_price,
                    min_allowed_price, max_allowed_price,
                    current_margin_pct, suggested_margin_pct,
                    expected_units_current, expected_units_suggested,
                    expected_revenue_delta, expected_profit_delta,
                    elasticity, elasticity_source, r_squared, confidence,
                    signal_type, reason, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending')
                """,
                (
                    prod["id"],
                    strategy,
                    prod["current_price"],
                    analysis["suggested"]["price"],
                    analysis["floor_price"],
                    analysis["ceiling_price"],
                    analysis["current"]["margin_pct"],
                    analysis["suggested"]["margin_pct"],
                    analysis["current"]["units"],
                    analysis["suggested"]["units"],
                    analysis["revenue_delta"],
                    analysis["profit_delta"],
                    analysis["elasticity"]["value"],
                    analysis["elasticity"]["source"],
                    analysis["elasticity"]["r_squared"],
                    analysis["confidence"],
                    analysis["signal_type"],
                    analysis["reason"],
                ),
            )
            created += 1
            total_profit_lift += max(0.0, float(analysis["profit_delta"]))

    return {
        "strategy": strategy,
        "strategy_label": STRATEGY_PROFILES[strategy]["label"],
        "recommendations_created": created,
        "projected_profit_lift": round(total_profit_lift, 2),
    }


def _apply_decision(
    conn: sqlite3.Connection,
    rec_id: int,
    decision: str,
    override_price: float | None,
    changed_by: str,
    note: str | None,
) -> dict[str, Any]:
    rec = conn.execute("SELECT * FROM price_recommendations WHERE id = ?", (rec_id,)).fetchone()
    if not rec:
        raise HTTPException(status_code=404, detail="Recommendation not found.")
    if rec["status"] != "pending":
        raise HTTPException(status_code=409, detail="Recommendation has already been decided.")

    prod = conn.execute("SELECT * FROM products WHERE id = ?", (rec["product_id"],)).fetchone()
    if not prod:
        raise HTTPException(status_code=404, detail="Product not found.")

    applied_price: float | None = None
    if decision in ("approved", "overridden"):
        applied_price = float(override_price) if (decision == "overridden" and override_price is not None) else float(rec["suggested_price"])
        if applied_price > float(prod["mrp"]):
            raise HTTPException(status_code=400, detail=f"Price cannot exceed MRP (₹{prod['mrp']:,.0f}).")

        old_p = float(prod["current_price"])
        old_m = gross_margin_pct(prod["cost_price"], prod["shipping_cost"], prod["platform_fee_pct"], old_p) * 100.0
        new_m = gross_margin_pct(prod["cost_price"], prod["shipping_cost"], prod["platform_fee_pct"], applied_price) * 100.0
        chg_pct = ((applied_price - old_p) / old_p * 100.0) if old_p > 0 else 0.0

        conn.execute(
            "UPDATE products SET current_price = ?, updated_at = datetime('now') WHERE id = ?",
            (applied_price, prod["id"]),
        )
        conn.execute(
            """
            INSERT INTO price_audit_log (
                product_id, sku, product_name, old_price, new_price, change_pct,
                old_margin_pct, new_margin_pct, action, changed_by, reason
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                prod["id"],
                prod["sku"],
                prod["name"],
                old_p,
                applied_price,
                round(chg_pct, 2),
                round(old_m, 2),
                round(new_m, 2),
                decision,
                changed_by,
                (note.strip() if note else rec["reason"]),
            ),
        )

    conn.execute(
        """
        UPDATE price_recommendations
        SET status = ?, applied_price = ?, decided_at = datetime('now')
        WHERE id = ?
        """,
        (decision, applied_price, rec_id),
    )

    updated = conn.execute("SELECT * FROM price_recommendations WHERE id = ?", (rec_id,)).fetchone()
    return dict(updated)


@app.post("/api/recommendations/{rec_id}/decision")
def decide_recommendation(rec_id: int, payload: RecommendationDecision) -> dict[str, Any]:
    if payload.decision == "overridden" and payload.override_price is None:
        raise HTTPException(status_code=400, detail="override_price is required when overriding.")
    with get_conn() as conn:
        return _apply_decision(
            conn=conn,
            rec_id=rec_id,
            decision=payload.decision,
            override_price=payload.override_price,
            changed_by=payload.changed_by,
            note=payload.note,
        )


@app.post("/api/recommendations/bulk-decision")
def bulk_decide_recommendations(payload: BulkDecisionRequest) -> dict[str, Any]:
    processed = 0
    with get_conn() as conn:
        for rec_id in payload.recommendation_ids:
            try:
                _apply_decision(conn, rec_id, payload.decision, None, payload.changed_by, None)
                processed += 1
            except HTTPException:
                continue
    return {"processed": processed, "decision": payload.decision}


@app.post("/api/simulate")
def simulate_price(payload: SimulateRequest) -> dict[str, Any]:
    strategy = payload.strategy if payload.strategy in STRATEGY_PROFILES else DEFAULT_STRATEGY
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM products WHERE id = ?", (payload.product_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Product not found.")
        sales = _fetch_sales(conn, payload.product_id)
        comps = _fetch_competitors(conn, payload.product_id)
        result = simulate_custom_price(
            product=dict(row),
            sales_rows=sales,
            competitor_rows=comps,
            target_price=payload.price,
            strategy=strategy,
            horizon_days=payload.horizon_days,
            competitor_shift_pct=payload.competitor_shift_pct,
        )
        result["product"] = _enrich_product(conn, row)
        result["competitors"] = comps
        return result


@app.get("/api/audit-log")
def get_audit_log(limit: int = Query(100, ge=1, le=500)) -> dict[str, Any]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM price_audit_log ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return {"items": [dict(r) for r in rows], "total": len(rows)}


@app.get("/api/export/prices.csv")
def export_prices_csv() -> StreamingResponse:
    with get_conn() as conn:
        rows = conn.execute("SELECT * FROM products ORDER BY category, sku").fetchall()
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            "sku",
            "name",
            "category",
            "cost_price",
            "platform_fee_pct",
            "shipping_cost",
            "current_price",
            "mrp",
            "gross_margin_pct",
            "min_allowed_price",
            "stock_qty",
        ])
        for r in rows:
            m = gross_margin_pct(r["cost_price"], r["shipping_cost"], r["platform_fee_pct"], r["current_price"]) * 100.0
            floor_p = min_allowed_price(r["cost_price"], r["shipping_cost"], r["platform_fee_pct"], r["min_margin_pct"], r["mrp"])
            writer.writerow([
                r["sku"], r["name"], r["category"], r["cost_price"],
                r["platform_fee_pct"], r["shipping_cost"], r["current_price"],
                r["mrp"], f"{m:.2f}", f"{floor_p:.2f}", r["stock_qty"],
            ])
        buf.seek(0)
        return StreamingResponse(
            iter([buf.getvalue()]),
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="marginiq-prices.csv"'},
        )


@app.post("/api/reset-demo")
def reset_demo_data() -> dict[str, Any]:
    seed_database(force=True)
    return {"status": "reset", "message": "Demo catalog and recommendations reset to baseline."}


# Mount frontend assets and serve SPA index.
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
def serve_index() -> FileResponse:
    return FileResponse(FRONTEND_DIR / "index.html")
