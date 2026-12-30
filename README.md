# MarginIQ — Dynamic Pricing & Margin Optimizer

**MarginIQ** is a full-stack business analytics and dynamic pricing application built with **FastAPI**, **SQLite**, a zero-dependency **hybrid rules + log-log OLS demand elasticity engine**, and a responsive, accessible **HTML/CSS/JS** dashboard.

> Pre-loaded with **32 realistic retail/D2C SKUs**, **120 days of daily sales history**, **multi-competitor market quotes**, and INR (`₹`) financial formatting.

---

## Features

- **Executive Overview Dashboard** — 30-day revenue, gross profit, blended margin %, pending profit lift, pricing risk signals, category margin-vs-target bars, and an interactive Price Position vs. Margin matrix.
- **Hybrid Pricing Engine** (`backend/pricing_engine.py`)
  - Fits a ridge-stabilized **log-log OLS demand elasticity model** per SKU (`ln(Q + 0.5) = β₀ + β₁·ln(P) + β₂·weekend + β₃·promo`), with automatic category-prior fallback when data is sparse or noisy.
  - Enforces strict **margin floor** and **MRP ceiling** guardrails plus single-step move caps.
  - Supports **4 business strategies**: *Maximize Profit*, *Protect Margin*, *Stay Competitive*, and *Clear Inventory*.
  - Generates plain-English pricing rationale and confidence scores for every recommendation.
- **Approval Queue** — Filter proposals by status or signal type, approve single items, bulk-approve positive lifts, override with a custom price (with floor/MRP hints), or reject.
- **Catalog & Competitor Tracker** — Searchable, filterable, **sortable responsive table** showing COGS + fees + shipping, gross margin %, competitor median gap, stock cover (days of supply), CSV import, and Shopify/WooCommerce-ready CSV export.
- **Interactive What-If Simulator** — Drag the price slider or simulate competitor price wars (`-20%` to `+20%`) across 30/60/90-day horizons and watch the live SVG profit curve, demand forecast, margin warnings, and stockout days update instantly.
- **Audit Log** — Full traceability of every approved or overridden price update.
- **Light & Dark Theme** — Native `color-scheme` support with automatic OS preference syncing and a manual toggle.

---

## Project Structure

```text
margin-iq/
├── backend/
│   ├── config.py           # Strategy profiles & runtime config
│   ├── db.py               # SQLite schema & connection helper
│   ├── pricing_engine.py   # Hybrid rules + log-log OLS elasticity optimizer
│   ├── schemas.py          # Pydantic request/validation models
│   ├── seed.py             # Deterministic 32-SKU / 120-day dataset generator
│   └── main.py             # FastAPI REST API + static frontend serving
├── frontend/
│   ├── index.html          # Semantic HTML5 shell & native <dialog> modals
│   ├── styles.css          # Design tokens, light/dark themes, responsive tables
│   ├── charts.js           # Zero-dependency interactive SVG charts
│   └── app.js              # SPA client logic & What-If simulator
├── tests/
│   └── test_pricing_engine.py
├── Dockerfile
├── .github/workflows/ci.yml
├── requirements.txt
└── run.py
```

---

## Quick Start

```bash
# 1. Install dependencies
python3 -m venv .venv
source .venv/bin/activate   # On Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 2. Run the app (auto-seeds SQLite DB on first launch)
python run.py
```

Open **http://localhost:8000** in your browser. Interactive API docs are available at **http://localhost:8000/docs**.

### Run with Docker

```bash
docker build -t margin-iq .
docker run -p 8000:8000 margin-iq
```

### Run Tests

```bash
python -m unittest discover -s tests -v
```

---

## Core API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/overview` | Blended KPIs, category margin breakdown, 30d trend, scatter matrix |
| `GET` | `/api/products` | Filterable catalog with margins, days of supply, competitor gaps |
| `POST` | `/api/products` | Add a new SKU |
| `POST` | `/api/products/{id}/price` | Update live price directly from simulator with audit log |
| `POST` | `/api/products/import` | Bulk CSV catalog import |
| `GET` | `/api/export/prices.csv` | Download current live prices as CSV |
| `GET` | `/api/recommendations` | List pending/approved/overridden/rejected proposals |
| `POST` | `/api/recommendations/run` | Re-run pricing engine for a chosen strategy |
| `POST` | `/api/recommendations/{id}/decision` | Approve, override, or reject a proposal |
| `POST` | `/api/recommendations/bulk-decision` | Bulk approve/reject recommendations |
| `POST` | `/api/simulate` | Simulate a custom price, horizon, and competitor shift |
| `GET` | `/api/audit-log` | Retrieve historical price-change audit entries |
| `POST` | `/api/reset-demo` | Restore baseline synthetic dataset |

---

## Pricing Model

For each candidate price $p$ between the margin-protected floor and MRP ceiling:

$$\text{Expected Profit}(p) = \bigl(p - c_{\text{eff}}(p)\bigr) \times \min\!\bigl(\hat{D}(p)\cdot H,\; S\bigr)$$

where $c_{\text{eff}}(p) = \text{COGS} + \text{shipping} + p \cdot \text{fee\_pct}$, $\hat{D}(p)$ is the predicted daily demand from the iso-elastic curve anchored to recent velocity (adjusted softly for competitor price gaps under competitive strategies), $H$ is the forecast horizon in days, and $S$ is current stock on hand.

---

## CSV Import Format

```csv
sku,name,category,cost_price,current_price,mrp,platform_fee_pct,shipping_cost,min_margin_pct,stock_qty
ELC-1099,Smart Desk Lamp,Electronics,620,1299,1899,0.14,55,0.18,80
```
