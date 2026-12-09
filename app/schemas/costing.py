from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.quote import Number, QuoteResult


class HoursQuoteRequest(BaseModel):
    """Hours in, cost and minimum price out. Give `engineers` OR `duration_weeks`, or neither (uses the config)."""

    model_config = ConfigDict(extra="forbid")

    hours: Decimal = Field(gt=0, le=100_000, description="Expected (calibrated) hours")
    hours_low: Decimal | None = Field(default=None, gt=0, le=100_000, description="Optimistic total, optional")
    hours_high: Decimal | None = Field(default=None, gt=0, le=100_000, description="Pessimistic total, optional")
    price_usd: Decimal | None = Field(default=None, gt=0, le=10_000_000)
    fx_rate: Decimal | None = Field(default=None, gt=0, le=1000)
    payroll_increase: Decimal | None = Field(default=None, ge=0, le=1)
    engineers: int | None = Field(default=None, ge=1, le=100)
    duration_weeks: int | None = Field(default=None, ge=1, le=260)

    @model_validator(mode="after")
    def _one_team_input(self) -> "HoursQuoteRequest":
        if self.engineers is not None and self.duration_weeks is not None:
            raise ValueError("send engineers or duration_weeks, not both")
        return self


class MinimumPrices(BaseModel):
    """USD prices rounded up to the next 100, for the optimistic, expected and pessimistic hours."""

    low: Number | None = None
    expected: Number | None = None
    high: Number | None = None


class HoursQuote(BaseModel):
    hours: Number
    engineers: int
    duration_weeks: int
    duration_months: Number
    blended_hourly_cost_egp: Number
    overhead_per_hour_egp: Number
    labour_cost_egp: Number  # before any payroll increase
    overhead_cost_egp: Number  # allocated per billable hour
    tools_cost_egp: Number
    fx_rate: Number
    payroll_increase: Number
    target_margin: Number
    minimum_price_usd: MinimumPrices  # reaches the target margin
    breakeven_price_usd: MinimumPrices  # zero margin
    quote: QuoteResult | None = None  # only when a price was sent
    rate_card_confirmed: bool
    warnings: list[str] = Field(default_factory=list)
