"""From hours to money (Scenario Pack v1). Plain arithmetic on the rate card, no AI.

    employer cost per month = gross pay + social insurance x min(pay, cap) + other on-costs x pay
    cost per billable hour  = employer cost per month / billable hours per month
    blended hourly cost     = sum(team share x cost per hour)
    overhead per hour       = ratio x blended hourly cost   (or: monthly overhead / (engineers x billable hours))
    contract cost           = hours x (blended + overhead per hour) + tools
    minimum price           = cost / (1 - target margin) / exchange rate

All rates are benchmarks or knobs until the agency confirms them (rate_card.confirmed in config.json).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.core.config import PricingConfig, RateCard
from app.schemas.costing import HoursQuote, HoursQuoteRequest, MinimumPrices
from app.schemas.quote import QuoteRequest
from app.services.pricing import ONE, ZERO, price_quote

WEEKS_PER_MONTH = Decimal("4.33")
CENT = Decimal("0.01")


def _money(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def employer_cost_per_month(gross: Decimal, rc: RateCard) -> Decimal:
    insurance = rc.social_insurance_rate * min(gross, rc.social_insurance_cap_egp)
    return gross + insurance + rc.other_on_costs_pct * gross


def level_hourly_costs(rc: RateCard) -> dict[str, Decimal]:
    return {level: employer_cost_per_month(gross, rc) / rc.billable_hours_per_month
            for level, gross in rc.monthly_gross_egp.items()}


def blended_hourly_cost(rc: RateCard) -> Decimal:
    hourly = level_hourly_costs(rc)
    return sum(rc.team_mix[level] * hourly[level] for level in hourly)


def blended_monthly_employer_cost(rc: RateCard) -> Decimal:
    return sum(rc.team_mix[level] * employer_cost_per_month(gross, rc) for level, gross in rc.monthly_gross_egp.items())


def blended_monthly_gross(rc: RateCard) -> Decimal:
    return sum(rc.team_mix[level] * gross for level, gross in rc.monthly_gross_egp.items())


def overhead_per_hour(cfg: PricingConfig) -> Decimal:
    oh = cfg.overhead
    if oh.monthly_egp is not None:
        return oh.monthly_egp / (oh.engineers * cfg.rate_card.billable_hours_per_month)
    return oh.ratio_of_labour * blended_hourly_cost(cfg.rate_card)


@dataclass(frozen=True)
class ContractCost:
    """Cost of one contract in EGP at today's pay levels."""

    hours: Decimal
    hourly_labour: Decimal
    hourly_overhead: Decimal
    labour: Decimal
    overhead: Decimal
    tools: Decimal
    overhead_scales: bool

    @property
    def total(self) -> Decimal:
        return self.labour + self.overhead + self.tools

    def total_with_growth(self, growth: Decimal) -> Decimal:
        """Payroll growth raises labour, and overhead too when it is tied to payroll. Tools stay fixed."""
        overhead = self.overhead * (ONE + growth) if self.overhead_scales else self.overhead
        return self.labour * (ONE + growth) + overhead + self.tools

    def overhead_with_growth(self, growth: Decimal) -> Decimal:
        return self.overhead * (ONE + growth) if self.overhead_scales else self.overhead


def contract_cost(hours: Decimal, cfg: PricingConfig) -> ContractCost:
    hourly_labour = blended_hourly_cost(cfg.rate_card)
    hourly_overhead = overhead_per_hour(cfg)
    return ContractCost(
        hours=hours, hourly_labour=hourly_labour, hourly_overhead=hourly_overhead,
        labour=hours * hourly_labour, overhead=hours * hourly_overhead,
        tools=cfg.rate_card.tools_and_cloud_egp, overhead_scales=cfg.overhead.scales_with_payroll,
    )


def duration_weeks(hours: Decimal, engineers: int, hours_per_week: Decimal) -> int:
    return max(1, math.ceil(hours / (engineers * hours_per_week)))


def engineers_needed(hours: Decimal, weeks: int, hours_per_week: Decimal) -> int:
    return max(1, math.ceil(hours / (weeks * hours_per_week)))


def minimum_price_usd(
    cost: ContractCost, payroll_growth: Decimal, fx: Decimal, cfg: PricingConfig, target_margin: Decimal
) -> Decimal | None:
    """Smallest USD price that still reaches `target_margin`. None if the target leaves nothing for costs."""
    denominator = ONE - target_margin
    if denominator <= 0:
        return None
    return cost.total_with_growth(payroll_growth) / denominator / fx


def round_up_100(x: Decimal | None) -> Decimal | None:
    return None if x is None else Decimal(math.ceil(x / 100) * 100)


def quote_from_hours(req: HoursQuoteRequest, cfg: PricingConfig) -> HoursQuote:
    rc = cfg.rate_card
    fx = req.fx_rate if req.fx_rate is not None else cfg.default_fx
    increase = req.payroll_increase if req.payroll_increase is not None else cfg.default_payroll_increase
    hpw = cfg.hours_per_engineer_week

    if req.duration_weeks is not None:
        weeks = req.duration_weeks
        engineers = engineers_needed(req.hours, weeks, hpw)
    else:
        engineers = req.engineers or cfg.engineers
        weeks = duration_weeks(req.hours, engineers, hpw)
    months = Decimal(weeks) / WEEKS_PER_MONTH

    cost = contract_cost(req.hours, cfg)

    def minimum(hours: Decimal | None, margin: Decimal) -> Decimal | None:
        if hours is None:
            return None
        return minimum_price_usd(contract_cost(hours, cfg), increase, fx, cfg, margin)

    def prices(margin: Decimal) -> dict[str, Decimal | None]:
        return {"low": minimum(req.hours_low, margin), "expected": minimum(req.hours, margin), "high": minimum(req.hours_high, margin)}

    target = prices(cfg.target_margin)
    breakeven = prices(ZERO)
    warnings: list[str] = []
    if not rc.confirmed:
        warnings.append("The rate card is a benchmark or placeholder. Replace it with your agency's real pay, on-costs and billable hours.")
    if target["expected"] is None:
        warnings.append("The target margin leaves nothing for costs, so no minimum price exists.")

    quote = None
    if req.price_usd is not None:
        quote = price_quote(
            QuoteRequest(price_usd=req.price_usd, fx_rate=fx, payroll_increase=increase), cfg,
            labour_egp=cost.labour, tools_egp=cost.tools, overhead_egp=cost.overhead_with_growth(increase),
            engineers=engineers, months=months,
        )
        if target["expected"] is not None and req.price_usd < target["expected"]:
            warnings.append("The price is below the minimum needed for the target margin.")
        if quote.margin_pct > Decimal("0.6"):
            warnings.append("Margin above 60% suggests the hours or rates are too low, or the price is much higher than the scope needs. Check both.")

    return HoursQuote(
        hours=req.hours, engineers=engineers, duration_weeks=weeks, duration_months=_money(months),
        blended_hourly_cost_egp=_money(cost.hourly_labour), overhead_per_hour_egp=_money(cost.hourly_overhead),
        labour_cost_egp=_money(cost.labour), overhead_cost_egp=_money(cost.overhead), tools_cost_egp=_money(cost.tools),
        fx_rate=fx, payroll_increase=increase, target_margin=cfg.target_margin,
        minimum_price_usd=MinimumPrices(**{k: round_up_100(v) for k, v in target.items()}),
        breakeven_price_usd=MinimumPrices(**{k: round_up_100(v) for k, v in breakeven.items()}),
        quote=quote, rate_card_confirmed=rc.confirmed, warnings=warnings,
    )
