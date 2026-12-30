"""Runtime configuration for MarginIQ."""

from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("MARGINIQ_DATA_DIR", BASE_DIR / "data"))
DB_PATH = Path(os.environ.get("MARGINIQ_DB_PATH", DATA_DIR / "marginiq.db"))
FRONTEND_DIR = BASE_DIR / "frontend"

CURRENCY_SYMBOL = os.environ.get("MARGINIQ_CURRENCY", "₹")

# Strategy profiles tune how the hybrid engine balances profit, margin, volume, and competitiveness.
STRATEGY_PROFILES: dict[str, dict] = {
    "profit_max": {
        "label": "Maximize Profit",
        "description": "Selects the price along each SKU's demand curve that maximizes 30-day gross profit within guardrails.",
        "min_margin_bonus": 0.0,
        "competitor_weight": 0.35,
        "overstock_discount_bias": 0.04,
        "low_stock_premium_bias": 0.05,
        "max_step_pct": 0.18,
    },
    "margin_protect": {
        "label": "Protect Margin",
        "description": "Enforces stricter margin floors (+4% buffer) and avoids aggressive discounting unless stock is aging badly.",
        "min_margin_bonus": 0.04,
        "competitor_weight": 0.15,
        "overstock_discount_bias": 0.015,
        "low_stock_premium_bias": 0.06,
        "max_step_pct": 0.15,
    },
    "competitive_match": {
        "label": "Stay Competitive",
        "description": "Tracks market median closely to protect buy-box share while refusing to breach your margin floor.",
        "min_margin_bonus": 0.0,
        "competitor_weight": 0.78,
        "overstock_discount_bias": 0.03,
        "low_stock_premium_bias": 0.02,
        "max_step_pct": 0.18,
    },
    "volume_clear": {
        "label": "Clear Inventory",
        "description": "Prioritizes faster sell-through on overstocked SKUs (>35 days of supply) to unlock working capital.",
        "min_margin_bonus": -0.02,
        "competitor_weight": 0.45,
        "overstock_discount_bias": 0.09,
        "low_stock_premium_bias": 0.02,
        "max_step_pct": 0.22,
    },
}

DEFAULT_STRATEGY = "profit_max"
