"""Unit and integration tests for MarginIQ pricing engine and database flow."""

from __future__ import annotations

import math
import os
import random
import tempfile
import unittest
from pathlib import Path

from backend import db
from backend.pricing_engine import (
    build_profit_curve,
    fit_log_log_elasticity,
    gross_margin_pct,
    min_allowed_price,
    simulate_custom_price,
)
from backend.seed import seed_database


class TestPricingEngine(unittest.TestCase):
    def test_margin_and_floor_math(self) -> None:
        floor_p = min_allowed_price(
            cost_price=500.0,
            shipping_cost=50.0,
            platform_fee_pct=0.10,
            min_margin_pct=0.20,
            mrp=1500.0,
        )
        m = gross_margin_pct(500.0, 50.0, 0.10, floor_p)
        self.assertAlmostEqual(m, 0.20, places=2)
        self.assertLessEqual(floor_p, 1500.0)

    def test_ols_elasticity_recovers_negative_slope(self) -> None:
        rng = random.Random(7)
        rows = []
        true_e = -1.6
        for i in range(90):
            price = rng.choice([800.0, 900.0, 1000.0, 1100.0, 1200.0])
            weekend = 1 if i % 7 in (5, 6) else 0
            promo = 1 if i % 20 == 0 else 0
            demand = 12.0 * ((price / 1000.0) ** true_e) * (1.2 if weekend else 1.0) * (1.25 if promo else 1.0)
            noise = math.exp(rng.gauss(0, 0.06))
            rows.append({
                "unit_price": price,
                "units_sold": max(1, int(round(demand * noise))),
                "is_weekend": weekend,
                "promo_flag": promo,
            })

        res = fit_log_log_elasticity(rows, category="Electronics", current_price=1000.0)
        self.assertEqual(res.source, "ols_sku")
        self.assertGreater(res.r_squared, 0.65)
        self.assertAlmostEqual(res.elasticity, true_e, delta=0.35)

    def test_sparse_history_falls_back_to_prior(self) -> None:
        rows = [{"unit_price": 500.0, "units_sold": 3, "is_weekend": 0, "promo_flag": 0} for _ in range(5)]
        res = fit_log_log_elasticity(rows, category="Essentials", current_price=500.0)
        self.assertEqual(res.source, "category_prior")
        self.assertLess(res.elasticity, 0.0)

    def test_guardrails_enforced_when_price_breaches_floor(self) -> None:
        product = {
            "id": 1,
            "sku": "TEST-1",
            "name": "Low Margin Item",
            "category": "Electronics",
            "cost_price": 800.0,
            "shipping_cost": 60.0,
            "platform_fee_pct": 0.14,
            "current_price": 1000.0,  # Breaches 20% floor
            "mrp": 1999.0,
            "min_margin_pct": 0.20,
            "target_margin_pct": 0.30,
            "stock_qty": 90,
            "reorder_point": 25,
        }
        res = build_profit_curve(product, [], [{"competitor_name": "CompA", "price": 1450.0, "in_stock": 1}])
        self.assertGreaterEqual(res["suggested"]["price"], res["floor_price"])
        self.assertLessEqual(res["suggested"]["price"], product["mrp"])
        self.assertEqual(res["signal_type"], "margin_floor")

    def test_simulator_warns_below_floor(self) -> None:
        product = {
            "id": 1,
            "sku": "TEST-2",
            "name": "Margin Warning Item",
            "category": "Personal Care",
            "cost_price": 300.0,
            "shipping_cost": 40.0,
            "platform_fee_pct": 0.12,
            "current_price": 699.0,
            "mrp": 999.0,
            "min_margin_pct": 0.22,
            "target_margin_pct": 0.38,
            "stock_qty": 120,
            "reorder_point": 30,
        }
        sim = simulate_custom_price(product, [], [], target_price=400.0)
        self.assertTrue(len(sim["selected"]["warnings"]) > 0)

    def test_seed_database_creates_catalog_and_recommendations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            temp_db = Path(tmp) / "test.db"
            orig_db = db.DB_PATH
            try:
                db.DB_PATH = temp_db
                created = seed_database(force=True)
                self.assertTrue(created)
                with db.get_conn(temp_db) as conn:
                    prod_count = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
                    sales_count = conn.execute("SELECT COUNT(*) FROM sales_history").fetchone()[0]
                    rec_count = conn.execute("SELECT COUNT(*) FROM price_recommendations").fetchone()[0]
                    self.assertGreaterEqual(prod_count, 30)
                    self.assertGreaterEqual(sales_count, 3000)
                    self.assertGreater(rec_count, 0)
            finally:
                db.DB_PATH = orig_db


if __name__ == "__main__":
    unittest.main()
