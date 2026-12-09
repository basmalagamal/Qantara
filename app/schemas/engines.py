"""Request and result shapes for the five financial tools plus our own unit economics.

Every request lists explicit inputs. Optional inputs fall back to data/config.json (the Scenario Pack).
Money is Decimal in Python and a plain number in JSON.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.quote import Number

IndexMode = Literal["none", "symmetric", "one_way"]
Pos = Field(ge=0)


class CostLines(BaseModel):
    labour_egp: Decimal = Field(ge=0, le=Decimal(10) ** 12)
    overhead_egp: Decimal = Field(ge=0, le=Decimal(10) ** 12)
    tools_egp: Decimal = Field(ge=0, le=Decimal(10) ** 12)


# ---------- 1. Break-even exchange rate ----------
class BreakEvenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    price_usd: Decimal = Field(gt=0, le=10_000_000)
    cost: CostLines
    fx_rate: Decimal | None = Field(default=None, gt=0, le=1000)
    target_margin: Decimal | None = Field(default=None, ge=0, lt=1)
    payroll_growth: Decimal = Field(default=Decimal(0), ge=0, le=1)
    indexation_share: Decimal = Field(default=Decimal(0), ge=0, le=1)
    indexation_mode: IndexMode = "symmetric"
    overhead_grows_with_payroll: bool = False
    fx_scenarios: list[Decimal] | None = None
    growth_scenarios: list[Decimal] | None = None


class GridCell(BaseModel):
    fx_rate: Number
    payroll_growth: Number
    margin_pct: Number
    target_met: bool


class BreakEvenResult(BaseModel):
    fx_rate: Number
    revenue_egp: Number
    total_cost_egp: Number
    margin_egp: Number
    margin_pct: Number
    target_margin: Number
    target_met: bool
    break_even_rate: Number | None
    target_rate: Number | None
    cushion: Number | None  # share the pound can strengthen before the contract loses money
    grid: list[GridCell]
    messages: list[str]


# ---------- 2. Contract cash curve ----------
class MilestoneIn(BaseModel):
    month: int = Field(ge=0, le=60)
    pct: Decimal = Field(gt=0, le=1)


class CashRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    price_usd: Decimal = Field(gt=0, le=10_000_000)
    total_cost_egp: Decimal = Field(ge=0, le=Decimal(10) ** 12)
    fx_rate: Decimal | None = Field(default=None, gt=0, le=1000)
    fx_rate_at_collection: Decimal | None = Field(default=None, gt=0, le=1000)
    milestones: list[MilestoneIn] | None = None
    delay_days: int = Field(default=60, ge=0, le=365)
    delivery_months: int | None = Field(default=None, ge=1, le=60)
    bad_debt_probability: Decimal | None = Field(default=None, ge=0, le=1)

    @model_validator(mode="after")
    def _milestones_add_up(self) -> "CashRequest":
        if self.milestones is not None and abs(sum(m.pct for m in self.milestones) - 1) > Decimal("0.001"):
            raise ValueError("milestone percentages must add up to 1")
        return self


class CashRow(BaseModel):
    month: int
    inflow_egp: Number
    outflow_egp: Number
    net_egp: Number
    cumulative_egp: Number


class CashResult(BaseModel):
    delay_days: int
    delay_months: int
    rows: list[CashRow]
    funding_gap_egp: Number
    lowest_cumulative_egp: Number
    lowest_month: int | None
    negative_months: list[int]
    payback_month: int | None
    final_cash_egp: Number
    retention_gate_balance_egp: Number  # cash that may be used for retention under the cash gate
    messages: list[str]


# ---------- 3. Price corridor ----------
class CorridorRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total_cost_egp: Decimal = Field(gt=0, le=Decimal(10) ** 12)
    fx_rate: Decimal | None = Field(default=None, gt=0, le=1000)
    target_margin: Decimal | None = Field(default=None, ge=0, lt=1)
    hours: Decimal | None = Field(default=None, gt=0, le=100_000)
    rate_low_usd: Decimal | None = Field(default=None, gt=0)
    rate_mid_usd: Decimal | None = Field(default=None, gt=0)
    rate_high_usd: Decimal | None = Field(default=None, gt=0)
    client_budget_usd: Decimal | None = Field(default=None, gt=0)  # only after a person confirmed it
    history_price_usd: Decimal | None = Field(default=None, gt=0)
    position: Decimal = Field(default=Decimal("0.5"), ge=0, le=1)
    bid_hours: Decimal | None = Field(default=None, gt=0)
    senior_hourly_cost_egp: Decimal | None = Field(default=None, gt=0)
    win_rate: Decimal | None = Field(default=None, gt=0, le=1)


class CorridorResult(BaseModel):
    fx_rate: Number
    break_even_price_usd: Number
    floor_price_usd: Number
    floor_price_rounded_usd: Number
    market_low_usd: Number | None
    market_mid_usd: Number | None
    market_high_usd: Number | None
    ceiling_usd: Number | None
    ceiling_source: str | None
    no_profitable_price: bool
    target_price_usd: Number | None
    margin_egp_at_test_price: Number | None
    margin_pct_at_test_price: Number | None
    test_price_usd: Number
    bid_cost_egp: Number
    min_win_probability: Number | None
    expected_value_egp: Number | None
    hours_of_senior_time_per_win: Number
    messages: list[str]


# ---------- 4. Capacity-aware floor ----------
class CapacityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    engineers: int = Field(ge=1, le=1000)
    hours: Decimal = Field(gt=0, le=100_000)
    delivery_months: Decimal = Field(gt=0, le=60)
    cost: CostLines
    fx_rate: Decimal | None = Field(default=None, gt=0, le=1000)
    target_margin: Decimal | None = Field(default=None, ge=0, lt=1)
    available_hours_per_month: Decimal | None = Field(default=None, gt=0)
    utilization_now: Decimal | None = Field(default=None, ge=0, le=1)
    utilization_target: Decimal | None = Field(default=None, ge=0, le=1)
    bench_factor: Decimal | None = Field(default=None, ge=0, le=1)
    hire_monthly_cost_egp: Decimal | None = Field(default=None, gt=0)
    displaced_margin_egp: Decimal | None = Field(default=None, ge=0)
    price_usd: Decimal | None = Field(default=None, gt=0)


class CapacityResult(BaseModel):
    idle_hours_per_month: Number
    needed_hours_per_month: Number
    idle_share: Number
    labour_counted_egp: Number
    break_even_price_usd: Number
    full_floor_usd: Number
    bench_floor_usd: Number
    hiring_step_cost_egp: Number
    guardrail_triggered: bool
    messages: list[str]


# ---------- 5. Retention funding plan ----------
class RetentionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    engineers: int = Field(ge=1, le=10000)
    annual_payroll_egp: Decimal = Field(gt=0, le=Decimal(10) ** 12)  # gross pay of all engineers per year
    payroll_month_egp: Decimal = Field(gt=0, le=Decimal(10) ** 12)  # employer cost of all engineers per month
    revenue_month_egp: Decimal = Field(gt=0, le=Decimal(10) ** 12)
    turnover: Decimal | None = Field(default=None, gt=0, le=1)
    replacement_cost_factor: Decimal | None = Field(default=None, gt=0, le=5)
    programme_effect: Decimal | None = Field(default=None, gt=0, le=1)
    budget_rate: Decimal | None = Field(default=None, ge=0, le=1)  # share of annual payroll
    budget_egp: Decimal | None = Field(default=None, ge=0)
    fx_change: Decimal = Field(default=Decimal("0.10"), ge=0, le=1)  # pound weakens by this much
    indexation_share: Decimal | None = Field(default=None, ge=0, le=1)
    windfall_cap: Decimal | None = Field(default=None, ge=0, le=1)

    @model_validator(mode="after")
    def _one_budget(self) -> "RetentionRequest":
        if self.budget_rate is not None and self.budget_egp is not None:
            raise ValueError("send budget_rate or budget_egp, not both")
        return self


class RetentionResult(BaseModel):
    budget_cap_rate: Number  # programme effect x turnover x replacement cost factor
    budget_rate_used: Number
    annual_budget_egp: Number
    average_annual_salary_egp: Number
    replacement_cost_per_leaver_egp: Number
    expected_departures_per_year: Number
    breakeven_departures_prevented: Number
    breakeven_share_of_expected: Number
    plausible: bool  # break-even share is within what the programme is assumed to prevent
    payroll_share_of_revenue: Number
    indexation_share_used: Number
    max_indexation_share: Number  # largest share where engineers' cut of a windfall stays within the cap
    windfall_month_egp: Number
    indexation_cost_month_egp: Number
    engineers_share_of_windfall: Number
    messages: list[str]


# ---------- Our own company (Lens B) ----------
class StartupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    price_usd: Decimal | None = Field(default=None, gt=0)
    variable_cost_usd: Decimal | None = Field(default=None, ge=0)
    monthly_churn: Decimal | None = Field(default=None, gt=0, le=1)
    cac_payback_months: Decimal | None = Field(default=None, gt=0)
    fixed_costs_usd: Decimal | None = Field(default=None, ge=0)


class FixedCostCase(BaseModel):
    fixed_costs_usd: Number
    break_even_customers: Number


class StartupResult(BaseModel):
    contribution_margin_usd: Number
    contribution_margin_ratio: Number
    expected_lifetime_months: Number
    lifetime_value_usd: Number
    cac_usd: Number
    ltv_to_cac: Number
    break_even_customers: Number
    sensitivity: list[FixedCostCase]
    messages: list[str]
