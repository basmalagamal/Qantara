"""Opportunity 5: retention funding plan.

Budget cap          r = programme effect x turnover x replacement cost factor        (share of annual payroll)
Replacement cost    = factor x average annual salary
Break-even          = budget / replacement cost per leaver   (departures that must be prevented per year)
Indexation (pound weakens by x): extra payroll = s x payroll x x ; windfall = revenue x x ;
                    engineers' share of the windfall = s x payroll / revenue
Largest indexation share within a windfall cap = min(1, cap x revenue / payroll)
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from app.core.config import PricingConfig
from app.schemas.engines import RetentionRequest, RetentionResult

CENT = Decimal("0.01")
BASIS = Decimal("0.0001")


def _m(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def _r(x: Decimal) -> Decimal:
    return x.quantize(BASIS, rounding=ROUND_HALF_UP)


def budget_cap_rate(turnover: Decimal, rho: Decimal, effect: Decimal) -> Decimal:
    return effect * turnover * rho


def retention_plan(req: RetentionRequest, cfg: PricingConfig) -> RetentionResult:
    rc = cfg.retention
    turnover = req.turnover or rc.turnover
    rho = req.replacement_cost_factor or rc.replacement_cost_factor
    effect = req.programme_effect or rc.programme_effect
    cap_rate = budget_cap_rate(turnover, rho, effect)

    if req.budget_egp is not None:
        budget = req.budget_egp
        rate_used = budget / req.annual_payroll_egp
    else:
        rate_used = req.budget_rate if req.budget_rate is not None else cap_rate
        budget = rate_used * req.annual_payroll_egp

    avg_salary = req.annual_payroll_egp / req.engineers
    replacement = rho * avg_salary
    expected = req.engineers * turnover
    breakeven = budget / replacement
    share_expected = breakeven / expected
    plausible = share_expected <= effect

    payroll_share = req.payroll_month_egp / req.revenue_month_egp
    cap = req.windfall_cap if req.windfall_cap is not None else cfg.policy.windfall_cap
    max_share = min(Decimal(1), cap / payroll_share)
    s = req.indexation_share if req.indexation_share is not None else max_share
    windfall = req.revenue_month_egp * req.fx_change
    cost = s * req.payroll_month_egp * req.fx_change
    eng_share = cost / windfall if windfall > 0 else Decimal(0)

    messages = [
        f"A budget of EGP {budget:,.0f} a year pays for itself if it prevents about {breakeven:.2f} departures a year "
        f"({share_expected:.0%} of the {expected:.1f} expected).",
    ]
    if plausible:
        messages.append("That is within what the programme is assumed to prevent.")
    else:
        messages.append("That is more than the programme is assumed to prevent. Lower the budget or aim it at the engineers most likely to leave.")
    messages.append("Indexation is hard to reverse, and its labour-law and tax treatment need legal review.")
    return RetentionResult(
        budget_cap_rate=_r(cap_rate), budget_rate_used=_r(rate_used), annual_budget_egp=_m(budget),
        average_annual_salary_egp=_m(avg_salary), replacement_cost_per_leaver_egp=_m(replacement),
        expected_departures_per_year=_m(expected), breakeven_departures_prevented=_r(breakeven),
        breakeven_share_of_expected=_r(share_expected), plausible=plausible, payroll_share_of_revenue=_r(payroll_share),
        indexation_share_used=_r(s), max_indexation_share=_r(max_share), windfall_month_egp=_m(windfall),
        indexation_cost_month_egp=_m(cost), engineers_share_of_windfall=_r(eng_share), messages=messages,
    )
