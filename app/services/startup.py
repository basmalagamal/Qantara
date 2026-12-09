"""Our own company (Lens B), for the pitch deck. Deterministic, with benchmark defaults.

    contribution margin = price - variable cost per customer per month
    break-even customers = fixed costs per month / contribution margin
    lifetime months = 1 / monthly churn ;  LTV = contribution margin x lifetime months
    CAC = CAC payback months x contribution margin ;  LTV:CAC = LTV / CAC
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from app.core.config import PricingConfig
from app.schemas.engines import FixedCostCase, StartupRequest, StartupResult

CENT = Decimal("0.01")
BASIS = Decimal("0.0001")
ONE = Decimal(1)


def _m(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def unit_economics(req: StartupRequest, cfg: PricingConfig) -> StartupResult:
    s = cfg.startup
    price = req.price_usd or s.price_usd
    variable = req.variable_cost_usd if req.variable_cost_usd is not None else s.variable_cost_usd
    churn = req.monthly_churn or s.monthly_churn
    payback = req.cac_payback_months or s.cac_payback_months
    fixed = req.fixed_costs_usd if req.fixed_costs_usd is not None else s.fixed_costs_usd

    cm = price - variable
    messages: list[str] = []
    if cm <= 0:
        messages.append("The variable cost is at least the price, so each customer loses money.")
        cm = Decimal("0.01")
    life = ONE / churn
    ltv = cm * life
    cac = payback * cm
    be = fixed / cm
    cases = [FixedCostCase(fixed_costs_usd=_m(f), break_even_customers=_m(f / cm)) for f in (fixed / 2, fixed, fixed * 2)]
    ratio = ltv / cac
    if ratio < 3:
        messages.append("LTV to CAC is below the common target of 3 to 1 (the lecturer's benchmark, not a proven fact).")
    messages.append("Churn, payback and fixed costs are benchmarks or knobs. We have no customer evidence yet.")
    return StartupResult(
        contribution_margin_usd=_m(cm), contribution_margin_ratio=(cm / price).quantize(BASIS, rounding=ROUND_HALF_UP),
        expected_lifetime_months=_m(life), lifetime_value_usd=_m(ltv), cac_usd=_m(cac),
        ltv_to_cac=_m(ratio), break_even_customers=_m(be), sensitivity=cases, messages=messages,
    )
