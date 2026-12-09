"""The orchestrator: one contract in, all five financial tools out, with the assumptions used."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.core.config import PricingConfig
from app.schemas.costing import MinimumPrices
from app.schemas.deals import CostSummary, DealRequest, DealResult
from app.schemas.engines import (
    BreakEvenRequest, CapacityRequest, CashRequest, CorridorRequest, CostLines, RetentionRequest,
)
from app.services.assumptions import AssumptionView
from app.services.capacity import capacity_floor
from app.services.cash import cash_curve
from app.services.corridor import price_corridor
from app.services.costing import (
    blended_monthly_employer_cost, blended_monthly_gross, contract_cost, employer_cost_per_month, minimum_price_usd,
    round_up_100,
)
from app.services.retention import retention_plan
from app.services.risk import analyze_break_even

STALE_RATE_DAYS = 7


def rate_age_days(as_of: str | None, today: date) -> int | None:
    if not as_of:
        return None
    try:
        return (today - date.fromisoformat(as_of)).days
    except ValueError:
        return None


def analyze_deal(
    req: DealRequest, cfg: PricingConfig, views: list[AssumptionView], rate_as_of: str | None, today: date | None = None
) -> DealResult:
    today = today or date.today()
    rc = cfg.rate_card
    fx = req.fx_rate if req.fx_rate is not None else cfg.default_fx
    cost = contract_cost(req.hours, cfg)
    price = req.price_usd if req.price_usd is not None else req.hours * cfg.corridor.rate_low_usd
    total_g = cost.total_with_growth(req.payroll_growth)
    lines = CostLines(labour_egp=cost.labour, overhead_egp=cost.overhead, tools_egp=cost.tools)
    mode = req.indexation_mode or cfg.policy.indexation_mode

    def minimum(hours: Decimal | None) -> Decimal | None:
        if hours is None:
            return None
        return minimum_price_usd(contract_cost(hours, cfg), req.payroll_growth, fx, cfg, cfg.target_margin)

    risk = analyze_break_even(BreakEvenRequest(
        price_usd=price, cost=lines, fx_rate=fx, payroll_growth=req.payroll_growth,
        indexation_share=req.indexation_share or Decimal(0), indexation_mode=mode,
        overhead_grows_with_payroll=cfg.overhead.scales_with_payroll,
    ), cfg)

    months = req.delivery_months or cfg.cash.delivery_months
    cash = [
        cash_curve(CashRequest(price_usd=price, total_cost_egp=total_g, fx_rate=fx, delay_days=days, delivery_months=months), cfg)
        for days in cfg.scenarios.payment_delay_days
    ]

    senior_hourly = employer_cost_per_month(rc.monthly_gross_egp["senior"], rc) / rc.billable_hours_per_month
    corridor = price_corridor(CorridorRequest(
        total_cost_egp=total_g, fx_rate=fx, hours=req.hours, client_budget_usd=req.client_budget_usd, position=req.position,
    ), cfg, senior_hourly)

    engineers = req.engineers or cfg.overhead.engineers
    capacity = capacity_floor(CapacityRequest(
        engineers=engineers, hours=req.hours, delivery_months=Decimal(months), cost=lines, fx_rate=fx,
        utilization_now=req.utilization_now,
    ), cfg, employer_cost_per_month(rc.monthly_gross_egp["mid"], rc))

    payroll_month = engineers * blended_monthly_employer_cost(rc)
    revenue_month = engineers * rc.billable_hours_per_month * cfg.corridor.rate_mid_usd * fx
    retention = retention_plan(RetentionRequest(
        engineers=engineers, annual_payroll_egp=engineers * blended_monthly_gross(rc) * 12,
        payroll_month_egp=payroll_month, revenue_month_egp=revenue_month, fx_change=req.fx_weakening,
        indexation_share=req.indexation_share,
    ), cfg)

    warnings: list[str] = []
    if not rc.confirmed:
        warnings.append("The rate card is a benchmark, not your agency's numbers. Replace it with your own.")
    age = rate_age_days(rate_as_of, today)
    if age is not None and age > STALE_RATE_DAYS:
        warnings.append(f"The exchange rate is {age} days old (as of {rate_as_of}). Update it from the CBE page.")
    if price < (minimum(req.hours) or Decimal(0)):
        warnings.append("The price is below the minimum needed for the target margin.")
    if risk.margin_pct > Decimal("0.6"):
        warnings.append("Margin above 60% suggests the hours or rates are too low, or the price is far above what the scope needs.")
    for block in (risk.messages, corridor.messages, capacity.messages, retention.messages):
        warnings.extend(block)
    for c in cash:
        if c.funding_gap_egp > 0:
            warnings.append(f"With a {c.delay_days}-day client delay the agency must finance EGP {c.funding_gap_egp:,.0f}.")
    overrides = sum(1 for v in views if v.label_effective == "YOURS")
    return DealResult(
        price_usd=price, fx_rate=fx, fx_rate_as_of=rate_as_of,
        costs=CostSummary(
            blended_hourly_labour_egp=cost.hourly_labour, overhead_per_hour_egp=cost.hourly_overhead, labour_egp=cost.labour,
            overhead_egp=cost.overhead, tools_egp=cost.tools, total_egp=cost.total, total_with_payroll_growth_egp=total_g),
        minimum_price_usd=MinimumPrices(low=round_up_100(minimum(req.hours_low)), expected=round_up_100(minimum(req.hours)),
                                        high=round_up_100(minimum(req.hours_high))),
        risk=risk, cash=cash, corridor=corridor, capacity=capacity, retention=retention,
        assumptions=views, overrides_count=overrides, warnings=warnings,
    )
