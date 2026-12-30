"""Deterministic synthetic dataset generator for MarginIQ demo catalog."""

from __future__ import annotations

from datetime import date, timedelta
import math
import random
from typing import Any

from backend.config import DEFAULT_STRATEGY
from backend.db import get_conn, init_db
from backend.pricing_engine import build_profit_curve, gross_margin_pct

# 32 realistic Indian retail / D2C SKUs across 5 categories with varied margin, stock & elasticity profiles.
SEED_PRODUCTS: list[dict[str, Any]] = [
    # Electronics
    {"sku": "ELC-1001", "name": "Wireless ANC Earbuds Pro", "category": "Electronics", "cost": 1450, "fee": 0.14, "ship": 55, "price": 2799, "mrp": 3999, "min_m": 0.18, "target_m": 0.32, "stock": 185, "reorder": 45, "elast": -1.85, "base_d": 7.5, "comp_bias": 0.96},
    {"sku": "ELC-1002", "name": "65W GaN Fast Charger", "category": "Electronics", "cost": 920, "fee": 0.14, "ship": 45, "price": 1799, "mrp": 2499, "min_m": 0.16, "target_m": 0.30, "stock": 42, "reorder": 50, "elast": -1.45, "base_d": 8.4, "comp_bias": 1.07},
    {"sku": "ELC-1003", "name": "Mechanical Compact Keyboard", "category": "Electronics", "cost": 1890, "fee": 0.14, "ship": 85, "price": 3499, "mrp": 4999, "min_m": 0.17, "target_m": 0.30, "stock": 260, "reorder": 30, "elast": -1.72, "base_d": 2.9, "comp_bias": 0.93},
    {"sku": "ELC-1004", "name": "1080p Smart Security Cam", "category": "Electronics", "cost": 1150, "fee": 0.14, "ship": 60, "price": 2199, "mrp": 2999, "min_m": 0.16, "target_m": 0.29, "stock": 95, "reorder": 35, "elast": -1.62, "base_d": 5.2, "comp_bias": 1.02},
    {"sku": "ELC-1005", "name": "USB-C 7-in-1 Aluminum Hub", "category": "Electronics", "cost": 780, "fee": 0.14, "ship": 40, "price": 1249, "mrp": 1999, "min_m": 0.18, "target_m": 0.32, "stock": 140, "reorder": 40, "elast": -1.50, "base_d": 6.0, "comp_bias": 1.09},
    {"sku": "ELC-1006", "name": "Portable Bluetooth Speaker", "category": "Electronics", "cost": 1050, "fee": 0.14, "ship": 70, "price": 2099, "mrp": 2999, "min_m": 0.16, "target_m": 0.30, "stock": 310, "reorder": 40, "elast": -1.95, "base_d": 4.2, "comp_bias": 0.92},
    {"sku": "ELC-1007", "name": "Ergonomic Vertical Mouse", "category": "Electronics", "cost": 680, "fee": 0.14, "ship": 45, "price": 1499, "mrp": 1999, "min_m": 0.18, "target_m": 0.33, "stock": 34, "reorder": 35, "elast": -1.35, "base_d": 5.8, "comp_bias": 1.06},

    # Home & Kitchen
    {"sku": "HMK-2001", "name": "Digital Air Fryer 4.2L", "category": "Home & Kitchen", "cost": 2650, "fee": 0.12, "ship": 140, "price": 4699, "mrp": 6499, "min_m": 0.17, "target_m": 0.29, "stock": 165, "reorder": 25, "elast": -1.52, "base_d": 2.4, "comp_bias": 0.95},
    {"sku": "HMK-2002", "name": "Tri-Ply Stainless Kadai 24cm", "category": "Home & Kitchen", "cost": 980, "fee": 0.12, "ship": 90, "price": 1899, "mrp": 2699, "min_m": 0.18, "target_m": 0.31, "stock": 110, "reorder": 30, "elast": -1.25, "base_d": 4.5, "comp_bias": 1.04},
    {"sku": "HMK-2003", "name": "Insulated Vacuum Flask 1L", "category": "Home & Kitchen", "cost": 360, "fee": 0.12, "ship": 50, "price": 799, "mrp": 1199, "min_m": 0.20, "target_m": 0.34, "stock": 420, "reorder": 60, "elast": -1.68, "base_d": 6.4, "comp_bias": 0.94},
    {"sku": "HMK-2004", "name": "Ceramic Pour-Over Kettle", "category": "Home & Kitchen", "cost": 740, "fee": 0.12, "ship": 75, "price": 1599, "mrp": 2199, "min_m": 0.18, "target_m": 0.33, "stock": 28, "reorder": 25, "elast": -1.18, "base_d": 4.1, "comp_bias": 1.08},
    {"sku": "HMK-2005", "name": "Memory Foam Contour Pillow", "category": "Home & Kitchen", "cost": 610, "fee": 0.12, "ship": 85, "price": 1349, "mrp": 2199, "min_m": 0.19, "target_m": 0.34, "stock": 290, "reorder": 40, "elast": -1.48, "base_d": 3.8, "comp_bias": 0.96},
    {"sku": "HMK-2006", "name": "Electric Milk Frother Handheld", "category": "Home & Kitchen", "cost": 260, "fee": 0.12, "ship": 40, "price": 469, "mrp": 799, "min_m": 0.20, "target_m": 0.35, "stock": 210, "reorder": 50, "elast": -1.40, "base_d": 8.0, "comp_bias": 1.12},

    # Personal Care
    {"sku": "PRC-3001", "name": "Vitamin C Glow Serum 30ml", "category": "Personal Care", "cost": 210, "fee": 0.11, "ship": 35, "price": 599, "mrp": 899, "min_m": 0.26, "target_m": 0.44, "stock": 230, "reorder": 70, "elast": -1.28, "base_d": 11.2, "comp_bias": 1.03},
    {"sku": "PRC-3002", "name": "Mineral Sunscreen SPF 50", "category": "Personal Care", "cost": 195, "fee": 0.11, "ship": 35, "price": 499, "mrp": 699, "min_m": 0.24, "target_m": 0.40, "stock": 62, "reorder": 80, "elast": -1.12, "base_d": 13.0, "comp_bias": 1.07},
    {"sku": "PRC-3003", "name": "Keratin Repair Shampoo 500ml", "category": "Personal Care", "cost": 240, "fee": 0.11, "ship": 45, "price": 649, "mrp": 899, "min_m": 0.22, "target_m": 0.38, "stock": 510, "reorder": 65, "elast": -1.42, "base_d": 6.8, "comp_bias": 0.91},
    {"sku": "PRC-3004", "name": "Sonic Electric Toothbrush", "category": "Personal Care", "cost": 790, "fee": 0.11, "ship": 50, "price": 1799, "mrp": 2499, "min_m": 0.22, "target_m": 0.36, "stock": 88, "reorder": 35, "elast": -1.32, "base_d": 4.9, "comp_bias": 1.01},
    {"sku": "PRC-3005", "name": "Beard Grooming Trimmer Kit", "category": "Personal Care", "cost": 690, "fee": 0.11, "ship": 55, "price": 1449, "mrp": 2099, "min_m": 0.20, "target_m": 0.35, "stock": 145, "reorder": 40, "elast": -1.58, "base_d": 5.5, "comp_bias": 0.95},
    {"sku": "PRC-3006", "name": "Ceramide Barrier Moisturizer", "category": "Personal Care", "cost": 235, "fee": 0.11, "ship": 35, "price": 549, "mrp": 799, "min_m": 0.25, "target_m": 0.42, "stock": 48, "reorder": 60, "elast": -1.08, "base_d": 9.4, "comp_bias": 1.09},

    # Apparel
    {"sku": "APP-4001", "name": "Organic Cotton Oxford Shirt", "category": "Apparel", "cost": 540, "fee": 0.15, "ship": 55, "price": 1399, "mrp": 2199, "min_m": 0.22, "target_m": 0.38, "stock": 380, "reorder": 50, "elast": -1.78, "base_d": 4.6, "comp_bias": 0.93},
    {"sku": "APP-4002", "name": "Performance Running Joggers", "category": "Apparel", "cost": 480, "fee": 0.15, "ship": 55, "price": 1199, "mrp": 1899, "min_m": 0.20, "target_m": 0.36, "stock": 160, "reorder": 45, "elast": -1.62, "base_d": 6.2, "comp_bias": 1.02},
    {"sku": "APP-4003", "name": "Merino Blend Crew Sweater", "category": "Apparel", "cost": 920, "fee": 0.15, "ship": 70, "price": 2199, "mrp": 3299, "min_m": 0.20, "target_m": 0.35, "stock": 220, "reorder": 25, "elast": -1.88, "base_d": 2.2, "comp_bias": 0.90},
    {"sku": "APP-4004", "name": "Everyday Canvas Tote Bag", "category": "Apparel", "cost": 260, "fee": 0.15, "ship": 40, "price": 699, "mrp": 999, "min_m": 0.22, "target_m": 0.37, "stock": 35, "reorder": 40, "elast": -1.30, "base_d": 6.5, "comp_bias": 1.08},
    {"sku": "APP-4005", "name": "Polarized UV400 Sunglasses", "category": "Apparel", "cost": 310, "fee": 0.15, "ship": 40, "price": 899, "mrp": 1499, "min_m": 0.25, "target_m": 0.42, "stock": 270, "reorder": 45, "elast": -1.55, "base_d": 5.0, "comp_bias": 0.97},
    {"sku": "APP-4006", "name": "Breathable Bamboo Socks (3-Pk)", "category": "Apparel", "cost": 165, "fee": 0.15, "ship": 35, "price": 349, "mrp": 599, "min_m": 0.20, "target_m": 0.35, "stock": 180, "reorder": 70, "elast": -1.45, "base_d": 9.8, "comp_bias": 1.11},

    # Essentials
    {"sku": "ESS-5001", "name": "Cold-Pressed Groundnut Oil 1L", "category": "Essentials", "cost": 255, "fee": 0.08, "ship": 35, "price": 429, "mrp": 499, "min_m": 0.14, "target_m": 0.24, "stock": 240, "reorder": 80, "elast": -0.82, "base_d": 14.5, "comp_bias": 1.04},
    {"sku": "ESS-5002", "name": "Arabica Whole Bean Coffee 500g", "category": "Essentials", "cost": 340, "fee": 0.08, "ship": 35, "price": 649, "mrp": 799, "min_m": 0.18, "target_m": 0.32, "stock": 52, "reorder": 60, "elast": -0.96, "base_d": 10.6, "comp_bias": 1.06},
    {"sku": "ESS-5003", "name": "Raw Multiflora Honey 500g", "category": "Essentials", "cost": 215, "fee": 0.08, "ship": 35, "price": 399, "mrp": 525, "min_m": 0.18, "target_m": 0.29, "stock": 390, "reorder": 70, "elast": -1.05, "base_d": 6.2, "comp_bias": 0.94},
    {"sku": "ESS-5004", "name": "Rolled Oats High Protein 1kg", "category": "Essentials", "cost": 180, "fee": 0.08, "ship": 35, "price": 329, "mrp": 425, "min_m": 0.15, "target_m": 0.26, "stock": 310, "reorder": 75, "elast": -0.92, "base_d": 12.1, "comp_bias": 1.02},
    {"sku": "ESS-5005", "name": "Plant Protein Blend 1kg", "category": "Essentials", "cost": 980, "fee": 0.08, "ship": 55, "price": 1799, "mrp": 2499, "min_m": 0.18, "target_m": 0.32, "stock": 140, "reorder": 40, "elast": -1.15, "base_d": 5.8, "comp_bias": 0.98},
    {"sku": "ESS-5006", "name": "Matcha Green Tea Tin 100g", "category": "Essentials", "cost": 310, "fee": 0.08, "ship": 35, "price": 699, "mrp": 949, "min_m": 0.22, "target_m": 0.36, "stock": 26, "reorder": 30, "elast": -0.88, "base_d": 4.9, "comp_bias": 1.08},
    {"sku": "ESS-5007", "name": "Organic Almond Butter 340g", "category": "Essentials", "cost": 295, "fee": 0.08, "ship": 35, "price": 459, "mrp": 649, "min_m": 0.16, "target_m": 0.28, "stock": 200, "reorder": 55, "elast": -0.98, "base_d": 7.0, "comp_bias": 1.10},
]

COMPETITORS = ["Amazon IN", "Flipkart", "BigBasket / Local"]


def seed_database(force: bool = False) -> bool:
    """Populate database with realistic products, 120 days of sales, competitor prices, and initial recommendations."""
    init_db()
    with get_conn() as conn:
        existing = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
        if existing > 0 and not force:
            return False

        if force:
            conn.executescript(
                """
                DELETE FROM price_audit_log;
                DELETE FROM price_recommendations;
                DELETE FROM competitor_prices;
                DELETE FROM sales_history;
                DELETE FROM products;
                """
            )

        rng = random.Random(42)
        today = date.today()
        num_days = 120

        for p in SEED_PRODUCTS:
            cur = conn.execute(
                """
                INSERT INTO products (
                    sku, name, category, cost_price, platform_fee_pct, shipping_cost,
                    current_price, mrp, min_margin_pct, target_margin_pct,
                    stock_qty, reorder_point, true_elasticity
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    p["sku"], p["name"], p["category"], p["cost"], p["fee"], p["ship"],
                    p["price"], p["mrp"], p["min_m"], p["target_m"],
                    p["stock"], p["reorder"], p["elast"],
                ),
            )
            product_id = cur.lastrowid

            # Generate 120 days of synthetic daily sales with price shifts so OLS fits cleanly.
            price_tiers = [0.88, 0.94, 1.0, 1.05, 1.10]
            active_mult = 1.0
            sales_batch: list[tuple[Any, ...]] = []

            for day_offset in range(num_days, 0, -1):
                sale_dt = today - timedelta(days=day_offset)
                if day_offset % 15 == 0:
                    active_mult = rng.choice(price_tiers)
                is_weekend = 1 if sale_dt.weekday() >= 5 else 0
                promo_flag = 1 if (day_offset % 28 in (0, 1, 2) or rng.random() < 0.04) else 0
                unit_price = round(min(p["mrp"], p["price"] * active_mult * (0.93 if promo_flag else 1.0)), 2)
                discount_pct = round(max(0.0, (p["mrp"] - unit_price) / p["mrp"] * 100.0), 1)

                price_ratio = unit_price / p["price"]
                seasonal = 1.0 + 0.14 * math.sin(2.0 * math.pi * day_offset / 30.0)
                weekend_boost = 1.24 if is_weekend else 1.0
                promo_boost = 1.28 if promo_flag else 1.0
                noise = rng.lognormvariate(0.0, 0.16)
                expected_q = p["base_d"] * (price_ratio ** p["elast"]) * seasonal * weekend_boost * promo_boost * noise
                units_sold = max(0, int(round(expected_q)))

                sales_batch.append(
                    (product_id, sale_dt.isoformat(), units_sold, unit_price, discount_pct, is_weekend, promo_flag)
                )

            conn.executemany(
                """
                INSERT INTO sales_history (
                    product_id, sale_date, units_sold, unit_price, discount_pct, is_weekend, promo_flag
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                sales_batch,
            )

            # Seed 3 competitor quotes per SKU.
            comp_batch: list[tuple[Any, ...]] = []
            for idx, comp_name in enumerate(COMPETITORS):
                jitter = rng.uniform(-0.04, 0.04) + (idx - 1) * 0.015
                comp_price = round(min(p["mrp"] * 1.03, p["price"] * p["comp_bias"] * (1.0 + jitter)), 2)
                in_stock = 0 if rng.random() < 0.08 else 1
                comp_batch.append((product_id, comp_name, comp_price, in_stock))

            conn.executemany(
                "INSERT INTO competitor_prices (product_id, competitor_name, price, in_stock) VALUES (?, ?, ?, ?)",
                comp_batch,
            )

        # Seed a few historical audit log entries so the Audit Log view feels alive on first launch.
        sample_products = conn.execute("SELECT * FROM products ORDER BY id LIMIT 4").fetchall()
        audit_notes = [
            ("ELC-1001", 2899, "Auto-approved margin uplift during high weekend demand."),
            ("HMK-2002", 1799, "Aligned closer to market median after competitor restock."),
            ("PRC-3001", 549, "Raised price to recover shipping surcharge increase."),
            ("ESS-5002", 619, "Low-stock premium applied while awaiting supplier shipment."),
        ]
        for row, (_, old_p, note) in zip(sample_products, audit_notes):
            new_p = float(row["current_price"])
            old_m = gross_margin_pct(row["cost_price"], row["shipping_cost"], row["platform_fee_pct"], old_p) * 100
            new_m = gross_margin_pct(row["cost_price"], row["shipping_cost"], row["platform_fee_pct"], new_p) * 100
            chg_pct = ((new_p - old_p) / old_p) * 100
            conn.execute(
                """
                INSERT INTO price_audit_log (
                    product_id, sku, product_name, old_price, new_price, change_pct,
                    old_margin_pct, new_margin_pct, action, changed_by, reason, changed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now', '-3 days'))
                """,
                (
                    row["id"], row["sku"], row["name"], old_p, new_p, round(chg_pct, 2),
                    round(old_m, 2), round(new_m, 2), "approved", "Aarav Mehta", note,
                ),
            )

        # Generate initial pending recommendations using the default strategy.
        products = [dict(r) for r in conn.execute("SELECT * FROM products ORDER BY id").fetchall()]
        for prod in products:
            sales = [
                dict(r) for r in conn.execute(
                    "SELECT * FROM sales_history WHERE product_id = ? ORDER BY sale_date",
                    (prod["id"],),
                ).fetchall()
            ]
            comps = [
                dict(r) for r in conn.execute(
                    "SELECT * FROM competitor_prices WHERE product_id = ?",
                    (prod["id"],),
                ).fetchall()
            ]
            analysis = build_profit_curve(prod, sales, comps, strategy=DEFAULT_STRATEGY)
            if abs(analysis["suggested"]["price"] - prod["current_price"]) < 1.0:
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
                    prod["id"], DEFAULT_STRATEGY, prod["current_price"], analysis["suggested"]["price"],
                    analysis["floor_price"], analysis["ceiling_price"],
                    analysis["current"]["margin_pct"], analysis["suggested"]["margin_pct"],
                    analysis["current"]["units"], analysis["suggested"]["units"],
                    analysis["revenue_delta"], analysis["profit_delta"],
                    analysis["elasticity"]["value"], analysis["elasticity"]["source"],
                    analysis["elasticity"]["r_squared"], analysis["confidence"],
                    analysis["signal_type"], analysis["reason"],
                ),
            )
    return True
