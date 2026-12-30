"""Hybrid rule-based + log-log OLS demand elasticity pricing engine."""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from typing import Any

from backend.config import DEFAULT_STRATEGY, STRATEGY_PROFILES

# Sensible category-level price elasticity priors used when SKU history is sparse or noisy.
CATEGORY_ELASTICITY_PRIORS: dict[str, float] = {
    "Electronics": -1.65,
    "Home & Kitchen": -1.35,
    "Personal Care": -1.20,
    "Apparel": -1.55,
    "Essentials": -0.85,
}
DEFAULT_ELASTICITY_PRIOR = -1.30


@dataclass
class ElasticityResult:
    elasticity: float
    intercept: float
    weekend_coef: float
    promo_coef: float
    r_squared: float
    sample_size: int
    source: str  # "ols_sku" | "category_prior"


def effective_unit_cost(cost_price: float, shipping_cost: float, platform_fee_pct: float, price: float) -> float:
    return cost_price + shipping_cost + (price * platform_fee_pct)


def gross_margin_pct(cost_price: float, shipping_cost: float, platform_fee_pct: float, price: float) -> float:
    if price <= 0:
        return 0.0
    eff = effective_unit_cost(cost_price, shipping_cost, platform_fee_pct, price)
    return (price - eff) / price


def min_allowed_price(
    cost_price: float,
    shipping_cost: float,
    platform_fee_pct: float,
    min_margin_pct: float,
    mrp: float,
) -> float:
    denom = max(0.05, 1.0 - platform_fee_pct - min_margin_pct)
    raw_floor = (cost_price + shipping_cost) / denom
    return round(min(raw_floor, mrp), 2)


def round_price_psychologically(price: float, floor: float, ceiling: float) -> float:
    """Apply clean retail endings (e.g., ₹299, ₹1,449) while strictly respecting guardrails."""
    if price >= 5000:
        rounded = round(price / 50.0) * 50.0 - 1.0
    elif price >= 1000:
        rounded = round(price / 20.0) * 20.0 - 1.0
    elif price >= 250:
        rounded = round(price / 10.0) * 10.0 - 1.0
    else:
        rounded = round(price)
    if rounded < floor:
        return round(math.ceil(floor), 2)
    if rounded > ceiling:
        return round(ceiling, 2)
    return round(rounded, 2)


def _solve_linear_system(matrix: list[list[float]], rhs: list[float]) -> list[float] | None:
    """Solve Ax = b using Gaussian elimination with partial pivoting."""
    n = len(rhs)
    a = [row[:] + [rhs[i]] for i, row in enumerate(matrix)]

    for col in range(n):
        pivot_row = max(range(col, n), key=lambda r: abs(a[r][col]))
        if abs(a[pivot_row][col]) < 1e-12:
            return None
        a[col], a[pivot_row] = a[pivot_row], a[col]
        pivot = a[col][col]
        for j in range(col, n + 1):
            a[col][j] /= pivot
        for row in range(n):
            if row == col:
                continue
            factor = a[row][col]
            for j in range(col, n + 1):
                a[row][j] -= factor * a[col][j]

    return [a[i][n] for i in range(n)]


def fit_log_log_elasticity(
    sales_rows: list[dict[str, Any]],
    category: str,
    current_price: float,
) -> ElasticityResult:
    """Fit ln(Q + 0.5) = b0 + b1*ln(P) + b2*weekend + b3*promo using ridge-stabilized OLS."""
    prior = CATEGORY_ELASTICITY_PRIORS.get(category, DEFAULT_ELASTICITY_PRIOR)

    valid_rows = [
        r for r in sales_rows
        if r.get("unit_price", 0) > 0 and r.get("units_sold", 0) >= 0
    ]

    if len(valid_rows) < 18:
        avg_daily = statistics.mean([r["units_sold"] for r in valid_rows]) if valid_rows else 3.0
        intercept = math.log(max(avg_daily, 0.5) + 0.5) - prior * math.log(max(current_price, 1.0))
        return ElasticityResult(
            elasticity=prior,
            intercept=intercept,
            weekend_coef=0.0,
            promo_coef=0.0,
            r_squared=0.0,
            sample_size=len(valid_rows),
            source="category_prior",
        )

    prices = {round(float(r["unit_price"]), 2) for r in valid_rows}
    if len(prices) < 3:
        avg_daily = statistics.mean([r["units_sold"] for r in valid_rows])
        intercept = math.log(max(avg_daily, 0.5) + 0.5) - prior * math.log(max(current_price, 1.0))
        return ElasticityResult(
            elasticity=prior,
            intercept=intercept,
            weekend_coef=0.0,
            promo_coef=0.0,
            r_squared=0.0,
            sample_size=len(valid_rows),
            source="category_prior",
        )

    x_rows: list[list[float]] = []
    y_vals: list[float] = []
    for r in valid_rows:
        x_rows.append([
            1.0,
            math.log(float(r["unit_price"])),
            float(r.get("is_weekend", 0)),
            float(r.get("promo_flag", 0)),
        ])
        y_vals.append(math.log(float(r["units_sold"]) + 0.5))

    p = 4
    xtx = [[0.0] * p for _ in range(p)]
    xty = [0.0] * p

    for xi, yi in zip(x_rows, y_vals):
        for j in range(p):
            xty[j] += xi[j] * yi
            for k in range(p):
                xtx[j][k] += xi[j] * xi[k]

    # Tiny ridge term on slope coefficients prevents near-singular matrices.
    for j in range(1, p):
        xtx[j][j] += 1e-4

    beta = _solve_linear_system(xtx, xty)
    if beta is None:
        avg_daily = statistics.mean([r["units_sold"] for r in valid_rows])
        intercept = math.log(max(avg_daily, 0.5) + 0.5) - prior * math.log(max(current_price, 1.0))
        return ElasticityResult(
            elasticity=prior,
            intercept=intercept,
            weekend_coef=0.0,
            promo_coef=0.0,
            r_squared=0.0,
            sample_size=len(valid_rows),
            source="category_prior",
        )

    y_mean = statistics.mean(y_vals)
    ss_tot = sum((y - y_mean) ** 2 for y in y_vals)
    ss_res = 0.0
    for xi, yi in zip(x_rows, y_vals):
        pred = sum(b * x for b, x in zip(beta, xi))
        ss_res += (yi - pred) ** 2
    r_squared = max(0.0, min(1.0, 1.0 - (ss_res / ss_tot))) if ss_tot > 1e-9 else 0.0

    b0, b1, b2, b3 = beta

    # If the regression produces an implausible upward slope or very weak fit, blend/fall back.
    if b1 > -0.20 or r_squared < 0.08:
        avg_daily = statistics.mean([r["units_sold"] for r in valid_rows])
        intercept = math.log(max(avg_daily, 0.5) + 0.5) - prior * math.log(max(current_price, 1.0))
        return ElasticityResult(
            elasticity=prior,
            intercept=intercept,
            weekend_coef=0.0,
            promo_coef=0.0,
            r_squared=round(r_squared, 3),
            sample_size=len(valid_rows),
            source="category_prior",
        )

    clamped_e = max(-4.2, min(-0.35, b1))
    # Re-center intercept at mean log-price/demand when elasticity was clamped.
    if abs(clamped_e - b1) > 1e-6:
        mean_x1 = statistics.mean([xi[1] for xi in x_rows])
        mean_x2 = statistics.mean([xi[2] for xi in x_rows])
        mean_x3 = statistics.mean([xi[3] for xi in x_rows])
        b0 = y_mean - clamped_e * mean_x1 - b2 * mean_x2 - b3 * mean_x3

    return ElasticityResult(
        elasticity=round(clamped_e, 3),
        intercept=b0,
        weekend_coef=b2,
        promo_coef=b3,
        r_squared=round(r_squared, 3),
        sample_size=len(valid_rows),
        source="ols_sku",
    )


def predict_daily_demand(
    price: float,
    anchor_price: float,
    anchor_daily_units: float,
    elasticity: float,
    competitor_median: float | None = None,
    competitor_weight: float = 0.0,
) -> float:
    """Predict daily units sold using iso-elastic demand anchored to recent velocity."""
    if price <= 0 or anchor_price <= 0:
        return 0.0
    base = max(0.05, anchor_daily_units) * ((price / anchor_price) ** elasticity)

    # Optional soft competitor cross-price pressure for strategy alignment.
    if competitor_median and competitor_median > 0 and competitor_weight > 0:
        rel_gap = (price - competitor_median) / competitor_median
        # Positive gap (more expensive than market) trims demand; undercutting boosts demand.
        comp_factor = math.exp(-competitor_weight * 0.65 * rel_gap)
        comp_factor = max(0.60, min(1.50, comp_factor))
        base *= comp_factor

    return max(0.0, base)


def compute_recent_daily_velocity(sales_rows: list[dict[str, Any]], lookback: int = 30) -> float:
    if not sales_rows:
        return 2.0
    recent = sales_rows[-lookback:]
    avg = statistics.mean([float(r["units_sold"]) for r in recent])
    return round(max(0.15, avg), 3)


def compute_competitor_stats(competitor_rows: list[dict[str, Any]]) -> dict[str, float | int | None]:
    in_stock = [float(r["price"]) for r in competitor_rows if r.get("in_stock", 1)]
    all_prices = in_stock if in_stock else [float(r["price"]) for r in competitor_rows if r.get("price", 0) > 0]
    if not all_prices:
        return {"min": None, "median": None, "max": None, "count": 0}
    return {
        "min": round(min(all_prices), 2),
        "median": round(statistics.median(all_prices), 2),
        "max": round(max(all_prices), 2),
        "count": len(all_prices),
    }


def build_profit_curve(
    product: dict[str, Any],
    sales_rows: list[dict[str, Any]],
    competitor_rows: list[dict[str, Any]],
    strategy: str = DEFAULT_STRATEGY,
    horizon_days: int = 30,
    competitor_shift_pct: float = 0.0,
    points: int = 36,
) -> dict[str, Any]:
    """Generate the full price-demand-profit curve and optimal recommendation point."""
    profile = STRATEGY_PROFILES.get(strategy, STRATEGY_PROFILES[DEFAULT_STRATEGY])
    cost = float(product["cost_price"])
    shipping = float(product["shipping_cost"])
    fee_pct = float(product["platform_fee_pct"])
    current_price = float(product["current_price"])
    mrp = float(product["mrp"])
    stock_qty = int(product["stock_qty"])
    base_min_margin = float(product["min_margin_pct"])
    effective_min_margin = max(0.05, min(0.75, base_min_margin + float(profile["min_margin_bonus"])))

    floor_price = min_allowed_price(cost, shipping, fee_pct, effective_min_margin, mrp)
    anchor_daily = compute_recent_daily_velocity(sales_rows, lookback=30)
    days_of_supply = round(stock_qty / anchor_daily, 1) if anchor_daily > 0 else 999.0

    comp_stats = compute_competitor_stats(competitor_rows)
    comp_median = comp_stats["median"]
    if comp_median is not None:
        comp_median = round(comp_median * (1.0 + competitor_shift_pct / 100.0), 2)

    elast = fit_log_log_elasticity(sales_rows, product["category"], current_price)

    # Search range widens slightly so the chart shows the full floor-to-MRP picture.
    curve_low = round(max(floor_price * 0.94, cost * 1.05), 2)
    curve_high = round(mrp, 2)
    if curve_high <= curve_low:
        curve_high = round(curve_low * 1.15, 2)

    step = (curve_high - curve_low) / max(1, points - 1)
    curve: list[dict[str, float]] = []

    comp_weight = float(profile["competitor_weight"])
    overstock_bias = float(profile["overstock_discount_bias"])
    low_stock_bias = float(profile["low_stock_premium_bias"])
    max_step = float(profile["max_step_pct"])

    # Candidate recommendation search range enforces guardrails AND max single-step move.
    step_low = current_price * (1.0 - max_step)
    step_high = current_price * (1.0 + max_step)
    rec_low = max(floor_price, step_low) if current_price >= floor_price else floor_price
    rec_high = min(mrp, step_high) if current_price <= mrp else mrp
    if rec_high < rec_low:
        rec_low = floor_price
        rec_high = mrp

    stock_cap = max(stock_qty, 1) if horizon_days >= 1 else 1

    def evaluate_price(p: float) -> dict[str, float]:
        daily_units = predict_daily_demand(
            price=p,
            anchor_price=current_price,
            anchor_daily_units=anchor_daily,
            elasticity=elast.elasticity,
            competitor_median=comp_median,
            competitor_weight=comp_weight * 0.35,
        )
        uncapped_units = daily_units * horizon_days
        sold_units = min(uncapped_units, float(stock_qty)) if stock_qty > 0 else 0.0
        eff_cost = effective_unit_cost(cost, shipping, fee_pct, p)
        unit_profit = p - eff_cost
        revenue = p * sold_units
        profit = unit_profit * sold_units
        margin = (unit_profit / p) if p > 0 else 0.0
        days_to_stockout = (stock_qty / daily_units) if daily_units > 0.01 else 999.0

        # Strategy objective score adds subtle inventory-aging and scarcity adjustments.
        score = profit
        if days_of_supply > 45 and p < current_price:
            discount_depth = (current_price - p) / current_price
            score += revenue * overstock_bias * discount_depth
        elif days_of_supply < 10 and p > current_price:
            lift_depth = (p - current_price) / current_price
            score += abs(profit) * low_stock_bias * (1.0 + lift_depth)

        if comp_median is not None and comp_weight > 0:
            gap_pct = (p - comp_median) / comp_median
            if gap_pct > 0.02:
                # Penalize drifting far above market median under competitive strategies.
                score -= revenue * comp_weight * 0.08 * gap_pct

        return {
            "price": round(p, 2),
            "daily_units": round(daily_units, 2),
            "units": round(sold_units, 1),
            "revenue": round(revenue, 2),
            "profit": round(profit, 2),
            "margin_pct": round(margin * 100.0, 2),
            "days_to_stockout": round(min(days_to_stockout, 999.0), 1),
            "score": score,
        }

    for i in range(points):
        p = curve_low + i * step
        pt = evaluate_price(p)
        curve.append({k: v for k, v in pt.items() if k != "score"})

    # Fine-grained grid search inside legal recommendation bounds.
    grid_steps = 80
    best_eval: dict[str, float] | None = None
    for i in range(grid_steps + 1):
        p = rec_low + (rec_high - rec_low) * (i / grid_steps)
        ev = evaluate_price(p)
        if best_eval is None or ev["score"] > best_eval["score"]:
            best_eval = ev

    assert best_eval is not None
    suggested_price = round_price_psychologically(best_eval["price"], floor_price, mrp)
    current_eval = evaluate_price(current_price)
    suggested_eval = evaluate_price(suggested_price)

    # Determine dominant pricing signal & clear business rationale.
    price_delta_pct = ((suggested_price - current_price) / current_price) * 100.0 if current_price > 0 else 0.0
    comp_gap_pct = (
        ((current_price - comp_median) / comp_median) * 100.0
        if comp_median and comp_median > 0
        else None
    )

    reasons: list[str] = []
    if current_price < floor_price - 0.5:
        signal_type = "margin_floor"
        reasons.append(
            f"Current price breaches the {effective_min_margin * 100:.0f}% margin floor; lifting to ₹{suggested_price:,.0f} restores healthy unit economics."
        )
    elif days_of_supply < 10 and stock_qty > 0 and price_delta_pct > 1.0:
        signal_type = "scarcity_lift"
        reasons.append(
            f"Low inventory cover ({days_of_supply:.0f} days left at {anchor_daily:.1f}/day); modest price lift protects stock and captures higher margin."
        )
    elif days_of_supply > 50 and price_delta_pct < -1.0:
        signal_type = "clearance_markdown"
        reasons.append(
            f"Slow-moving stock ({days_of_supply:.0f} days of supply); targeted markdown accelerates sell-through and frees working capital."
        )
    elif comp_gap_pct is not None and comp_gap_pct > 5.0 and price_delta_pct < -1.0:
        signal_type = "competitor_undercut"
        reasons.append(
            f"Priced {comp_gap_pct:.1f}% above competitor median (₹{comp_median:,.0f}); aligning closer recovers demand without breaking floor."
        )
    elif comp_gap_pct is not None and comp_gap_pct < -4.0 and price_delta_pct > 1.0:
        signal_type = "headroom_capture"
        reasons.append(
            f"Priced {abs(comp_gap_pct):.1f}% below competitor median (₹{comp_median:,.0f}); room to capture margin while staying competitive."
        )
    elif abs(price_delta_pct) <= 1.2:
        signal_type = "optimal_hold"
        reasons.append("Current price is already near the optimal profit zone under the selected strategy.")
    else:
        signal_type = "elasticity_opt"
        direction = "raise" if price_delta_pct > 0 else "lower"
        reasons.append(
            f"Demand elasticity ({elast.elasticity:.2f}) indicates a {direction} of {abs(price_delta_pct):.1f}% improves {horizon_days}-day gross profit."
        )

    profit_delta = round(suggested_eval["profit"] - current_eval["profit"], 2)
    revenue_delta = round(suggested_eval["revenue"] - current_eval["revenue"], 2)

    # Confidence combines sample coverage, fit R², and whether elasticity came from SKU data.
    sample_factor = min(1.0, elast.sample_size / 90.0)
    if elast.source == "ols_sku":
        confidence = 0.52 + 0.28 * elast.r_squared + 0.20 * sample_factor
    else:
        confidence = 0.42 + 0.14 * sample_factor
    if comp_stats["count"] >= 2:
        confidence += 0.04
    confidence = round(min(0.96, max(0.35, confidence)), 2)

    return {
        "strategy": strategy,
        "horizon_days": horizon_days,
        "floor_price": floor_price,
        "ceiling_price": round(mrp, 2),
        "effective_min_margin_pct": round(effective_min_margin * 100.0, 1),
        "anchor_daily_units": anchor_daily,
        "days_of_supply": days_of_supply,
        "stock_cap": stock_cap,
        "competitor": {
            **comp_stats,
            "shifted_median": comp_median,
            "gap_pct": round(comp_gap_pct, 1) if comp_gap_pct is not None else None,
        },
        "elasticity": {
            "value": elast.elasticity,
            "r_squared": elast.r_squared,
            "sample_size": elast.sample_size,
            "source": elast.source,
        },
        "current": current_eval,
        "suggested": suggested_eval,
        "profit_delta": profit_delta,
        "revenue_delta": revenue_delta,
        "price_delta_pct": round(price_delta_pct, 2),
        "confidence": confidence,
        "signal_type": signal_type,
        "reason": " ".join(reasons),
        "curve": curve,
    }


def simulate_custom_price(
    product: dict[str, Any],
    sales_rows: list[dict[str, Any]],
    competitor_rows: list[dict[str, Any]],
    target_price: float,
    strategy: str = DEFAULT_STRATEGY,
    horizon_days: int = 30,
    competitor_shift_pct: float = 0.0,
) -> dict[str, Any]:
    analysis = build_profit_curve(
        product=product,
        sales_rows=sales_rows,
        competitor_rows=competitor_rows,
        strategy=strategy,
        horizon_days=horizon_days,
        competitor_shift_pct=competitor_shift_pct,
        points=41,
    )
    profile = STRATEGY_PROFILES.get(strategy, STRATEGY_PROFILES[DEFAULT_STRATEGY])
    cost = float(product["cost_price"])
    shipping = float(product["shipping_cost"])
    fee_pct = float(product["platform_fee_pct"])
    current_price = float(product["current_price"])
    stock_qty = int(product["stock_qty"])
    anchor_daily = analysis["anchor_daily_units"]
    comp_median = analysis["competitor"]["shifted_median"]

    daily_units = predict_daily_demand(
        price=target_price,
        anchor_price=current_price,
        anchor_daily_units=anchor_daily,
        elasticity=analysis["elasticity"]["value"],
        competitor_median=comp_median,
        competitor_weight=float(profile["competitor_weight"]) * 0.35,
    )
    sold_units = min(daily_units * horizon_days, float(stock_qty)) if stock_qty > 0 else 0.0
    eff_cost = effective_unit_cost(cost, shipping, fee_pct, target_price)
    unit_profit = target_price - eff_cost
    revenue = target_price * sold_units
    profit = unit_profit * sold_units
    margin_pct = (unit_profit / target_price * 100.0) if target_price > 0 else 0.0
    days_to_stockout = (stock_qty / daily_units) if daily_units > 0.01 else 999.0

    warnings: list[str] = []
    if target_price < analysis["floor_price"]:
        warnings.append(
            f"Below margin floor (₹{analysis['floor_price']:,.0f}); margin drops under {analysis['effective_min_margin_pct']:.0f}%."
        )
    if target_price > analysis["ceiling_price"]:
        warnings.append(f"Exceeds MRP ceiling (₹{analysis['ceiling_price']:,.0f}).")
    if days_to_stockout < 10 and stock_qty > 0:
        warnings.append(f"At this price, stock could run out in ~{days_to_stockout:.0f} days before reorder.")
    if margin_pct < 0:
        warnings.append("Negative unit profit — selling at a loss!")

    selected = {
        "price": round(target_price, 2),
        "daily_units": round(daily_units, 2),
        "units": round(sold_units, 1),
        "revenue": round(revenue, 2),
        "profit": round(profit, 2),
        "margin_pct": round(margin_pct, 2),
        "days_to_stockout": round(min(days_to_stockout, 999.0), 1),
        "profit_delta": round(profit - analysis["current"]["profit"], 2),
        "revenue_delta": round(revenue - analysis["current"]["revenue"], 2),
        "units_delta": round(sold_units - analysis["current"]["units"], 1),
        "margin_delta_pts": round(margin_pct - analysis["current"]["margin_pct"], 2),
        "warnings": warnings,
    }
    analysis["selected"] = selected
    return analysis
