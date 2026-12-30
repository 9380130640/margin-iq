"""Pydantic schemas for MarginIQ API requests and responses."""

from typing import Literal
from pydantic import BaseModel, Field, model_validator


class ProductCreate(BaseModel):
    sku: str = Field(..., min_length=2, max_length=40)
    name: str = Field(..., min_length=2, max_length=140)
    category: str = Field(..., min_length=2, max_length=60)
    cost_price: float = Field(..., gt=0)
    platform_fee_pct: float = Field(0.10, ge=0, lt=0.55)
    shipping_cost: float = Field(40.0, ge=0)
    current_price: float = Field(..., gt=0)
    mrp: float = Field(..., gt=0)
    min_margin_pct: float = Field(0.15, ge=0, lt=0.75)
    target_margin_pct: float = Field(0.28, ge=0, lt=0.80)
    stock_qty: int = Field(0, ge=0)
    reorder_point: int = Field(25, ge=0)

    @model_validator(mode="after")
    def validate_prices(self) -> "ProductCreate":
        if self.mrp < self.cost_price:
            raise ValueError("MRP must be greater than or equal to cost price.")
        if self.current_price > self.mrp:
            raise ValueError("Current price cannot exceed MRP.")
        return self


class CompetitorPriceInput(BaseModel):
    competitor_name: str = Field(..., min_length=2, max_length=60)
    price: float = Field(..., gt=0)
    in_stock: bool = True


class RunEngineRequest(BaseModel):
    strategy: str = Field("profit_max")


class RecommendationDecision(BaseModel):
    decision: Literal["approved", "overridden", "rejected"]
    override_price: float | None = Field(default=None, gt=0)
    changed_by: str = Field("Pricing Manager", min_length=1, max_length=80)
    note: str | None = Field(default=None, max_length=240)


class SimulateRequest(BaseModel):
    product_id: int
    price: float = Field(..., gt=0)
    strategy: str = Field("profit_max")
    horizon_days: int = Field(30, ge=7, le=180)
    competitor_shift_pct: float = Field(0.0, ge=-30.0, le=30.0)


class BulkDecisionRequest(BaseModel):
    recommendation_ids: list[int] = Field(..., min_length=1)
    decision: Literal["approved", "rejected"] = "approved"
    changed_by: str = Field("Pricing Manager", min_length=1, max_length=80)
