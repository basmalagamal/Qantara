"""Shapes of the data going in and out of the pricing engine.

Money is Decimal inside Python (no 0.1 + 0.2 surprises) but is written as a plain
number in JSON, so the web page can use it directly.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

Number = Annotated[
    Decimal, PlainSerializer(lambda v: float(v), return_type=float, when_used="json")
]


class QuoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    price_usd: Decimal = Field(gt=0, le=10_000_000, description="Contract price in USD")
    fx_rate: Decimal = Field(gt=0, le=1000, description="EGP per 1 USD")
    payroll_increase: Decimal = Field(
        default=Decimal("0.10"), ge=0, le=1, description="0.10 means payroll rises 10%"
    )


class ScenarioRequest(QuoteRequest):
    """Scenario grid input. Send `hours` (scoped, calibrated) to price the actual project cost;
    without it the legacy flat labour base from config.json is used."""

    hours: Decimal | None = Field(default=None, gt=0, le=100_000)


class BarShares(BaseModel):
    """Where each pound of revenue goes. The four values add up to 1."""

    payroll: Number
    overhead: Number
    retention_pool: Number
    kept_margin: Number


class QuoteResult(BaseModel):
    revenue_egp: Number
    labour_cost_egp: Number
    overhead_egp: Number
    tools_cost_egp: Number = Decimal(0)
    total_cost_egp: Number
    margin_egp: Number
    margin_pct: Number  # fraction, 0.4056 means 40.56%
    target_margin: Number
    target_met: bool
    surplus_egp: Number
    retention_pool_egp: Number
    per_engineer_monthly_egp: Number
    bar: BarShares


class ScenarioCell(BaseModel):
    fx_rate: Number
    payroll_increase: Number
    margin_pct: Number
    retention_pool_egp: Number
    target_met: bool
