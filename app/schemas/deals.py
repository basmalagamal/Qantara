from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.costing import MinimumPrices
from app.schemas.engines import (
    BreakEvenResult, CapacityResult, CashResult, CorridorResult, IndexMode, RetentionResult,
)
from app.schemas.quote import Number
from app.services.assumptions import AssumptionView


class DealRequest(BaseModel):
    """One contract in, every financial tool out. Everything except `hours` falls back to the Scenario Pack."""

    model_config = ConfigDict(extra="forbid")

    hours: Decimal = Field(gt=0, le=100_000, description="Expected (calibrated) hours")
    hours_low: Decimal | None = Field(default=None, gt=0, le=100_000)
    hours_high: Decimal | None = Field(default=None, gt=0, le=100_000)
    price_usd: Decimal | None = Field(default=None, gt=0, le=10_000_000, description="Default: hours x the low market rate")
    fx_rate: Decimal | None = Field(default=None, gt=0, le=1000)
    payroll_growth: Decimal = Field(default=Decimal(0), ge=0, le=1)
    delivery_months: int | None = Field(default=None, ge=1, le=60)
    payment_delay_days: int | None = Field(default=None, ge=0, le=365)
    client_budget_usd: Decimal | None = Field(default=None, gt=0)  # only after a person confirmed it
    indexation_share: Decimal | None = Field(default=None, ge=0, le=1)
    indexation_mode: IndexMode | None = None
    utilization_now: Decimal | None = Field(default=None, ge=0, le=1)
    engineers: int | None = Field(default=None, ge=1, le=1000, description="Agency size, for capacity and retention")
    position: Decimal = Field(default=Decimal("0.5"), ge=0, le=1)
    fx_weakening: Decimal = Field(default=Decimal("0.10"), ge=0, le=1)


class CostSummary(BaseModel):
    blended_hourly_labour_egp: Number
    overhead_per_hour_egp: Number
    labour_egp: Number
    overhead_egp: Number
    tools_egp: Number
    total_egp: Number
    total_with_payroll_growth_egp: Number


class DealResult(BaseModel):
    price_usd: Number
    fx_rate: Number
    fx_rate_as_of: str | None
    costs: CostSummary
    minimum_price_usd: MinimumPrices
    risk: BreakEvenResult
    cash: list[CashResult]  # one per client payment delay scenario
    corridor: CorridorResult
    capacity: CapacityResult
    retention: RetentionResult
    assumptions: list[AssumptionView]
    overrides_count: int
    warnings: list[str]
