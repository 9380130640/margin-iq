"""SQLite database initialization and connection helpers."""

from contextlib import contextmanager
from pathlib import Path
import sqlite3
from typing import Iterator

from backend.config import DB_PATH

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sku TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    cost_price REAL NOT NULL CHECK (cost_price > 0),
    platform_fee_pct REAL NOT NULL DEFAULT 0.10 CHECK (platform_fee_pct >= 0 AND platform_fee_pct < 0.6),
    shipping_cost REAL NOT NULL DEFAULT 40.0 CHECK (shipping_cost >= 0),
    current_price REAL NOT NULL CHECK (current_price > 0),
    mrp REAL NOT NULL CHECK (mrp > 0),
    min_margin_pct REAL NOT NULL DEFAULT 0.15 CHECK (min_margin_pct >= 0 AND min_margin_pct < 0.8),
    stock_qty INTEGER NOT NULL DEFAULT 0 CHECK (stock_qty >= 0),
    reorder_point INTEGER NOT NULL DEFAULT 25 CHECK (reorder_point >= 0),
    target_margin_pct REAL NOT NULL DEFAULT 0.28 CHECK (target_margin_pct >= 0 AND target_margin_pct < 0.85),
    true_elasticity REAL DEFAULT NULL,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS sales_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL,
    sale_date TEXT NOT NULL,
    units_sold INTEGER NOT NULL CHECK (units_sold >= 0),
    unit_price REAL NOT NULL CHECK (unit_price > 0),
    discount_pct REAL NOT NULL DEFAULT 0.0,
    is_weekend INTEGER NOT NULL DEFAULT 0,
    promo_flag INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_sales_product_date ON sales_history(product_id, sale_date);

CREATE TABLE IF NOT EXISTS competitor_prices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL,
    competitor_name TEXT NOT NULL,
    price REAL NOT NULL CHECK (price > 0),
    in_stock INTEGER NOT NULL DEFAULT 1,
    recorded_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_comp_product ON competitor_prices(product_id);

CREATE TABLE IF NOT EXISTS price_recommendations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL,
    strategy TEXT NOT NULL DEFAULT 'profit_max',
    current_price REAL NOT NULL,
    suggested_price REAL NOT NULL,
    min_allowed_price REAL NOT NULL,
    max_allowed_price REAL NOT NULL,
    current_margin_pct REAL NOT NULL,
    suggested_margin_pct REAL NOT NULL,
    expected_units_current REAL NOT NULL,
    expected_units_suggested REAL NOT NULL,
    expected_revenue_delta REAL NOT NULL,
    expected_profit_delta REAL NOT NULL,
    elasticity REAL NOT NULL,
    elasticity_source TEXT NOT NULL,
    r_squared REAL NOT NULL,
    confidence REAL NOT NULL,
    signal_type TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'overridden', 'rejected')),
    applied_price REAL DEFAULT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    decided_at TEXT DEFAULT NULL,
    FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_recs_status ON price_recommendations(status, created_at DESC);

CREATE TABLE IF NOT EXISTS price_audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL,
    sku TEXT NOT NULL,
    product_name TEXT NOT NULL,
    old_price REAL NOT NULL,
    new_price REAL NOT NULL,
    change_pct REAL NOT NULL,
    old_margin_pct REAL NOT NULL,
    new_margin_pct REAL NOT NULL,
    action TEXT NOT NULL,
    changed_by TEXT NOT NULL DEFAULT 'Pricing Manager',
    reason TEXT NOT NULL,
    changed_at TEXT NOT NULL DEFAULT (datetime('now')),
    FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
);
"""


def init_db(db_path: Path | None = None) -> None:
    target = db_path or DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(target) as conn:
        conn.executescript(SCHEMA_SQL)
        conn.commit()


@contextmanager
def get_conn(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    target = db_path or DB_PATH
    conn = sqlite3.connect(target, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
