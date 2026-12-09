"""Opportunity 1: break-even exchange rate.

If every cost is in pounds, margin % = 1 - break-even rate / today's rate: the margin is also the share
the pound can strengthen before the contract loses money.

    break-even rate = total cost / price
    target rate     = total cost / (price x (1 - target margin))
With a share s of labour indexed to the dollar (reference rate = today's rate):
    break-even rate = (other costs + labour x (1 - s)) / (price - labour x s / reference rate)
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from app.core.config import PricingConfig
from app.schemas.engines import BreakEvenRequest, BreakEvenResult, GridCell, IndexMode

ONE = Decimal(1)
CENT = Decimal("0.01")
BASIS = Decimal("0.0001")


def _m(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def _r(x: Decimal) -> Decimal:
    return x.quantize(BASIS, rounding=ROUND_HALF_UP)


def _grown(req: BreakEvenRequest, growth: Decimal) -> tuple[Decimal, Decimal]:
    labour = req.cost.labour_egp * (ONE + growth)
    overhead = req.cost.overhead_egp * (ONE + growth) if req.overhead_grows_with_payroll else req.cost.overhead_egp
    return labour, overhead


def cost_at(labour: Decimal, overhead: Decimal, tools: Decimal, fx: Decimal, fx0: Decimal,
            share: Decimal, mode: IndexMode) -> Decimal:
    """Total cost when `share` of labour follows the exchange rate relative to the reference rate."""
    if share == 0 or mode == "none":
        pay = labour
    else:
        ratio = fx / fx0
        factor = (ONE - share) + share * (ratio if mode == "symmetric" else max(ONE, ratio))
        pay = labour * factor
    return pay + overhead + tools


def _solve(labour: Decimal, other: Decimal, revenue_per_rate: Decimal, share: Decimal, mode: IndexMode,
           fx0: Decimal) -> Decimal | None:
    """Rate where revenue_per_rate x rate = other + labour x indexed factor."""
    unindexed = (other + labour) / revenue_per_rate
    if share == 0 or mode == "none":
        return unindexed
    if mode == "one_way" and unindexed <= fx0:
        return unindexed  # below today's rate one-way pay does not fall, so indexation does not help
    denominator = revenue_per_rate - labour * share / fx0
    if denominator <= 0:
        return None
    return (other + labour * (ONE - share)) / denominator


def break_even_rate(req: BreakEvenRequest, fx0: Decimal, growth: Decimal, margin: Decimal = Decimal(0)) -> Decimal | None:
    labour, overhead = _grown(req, growth)
    other = overhead + req.cost.tools_egp
    return _solve(labour, other, req.price_usd * (ONE - margin), req.indexation_share, req.indexation_mode, fx0)


def analyze_break_even(req: BreakEvenRequest, cfg: PricingConfig) -> BreakEvenResult:
    fx = req.fx_rate if req.fx_rate is not None else cfg.default_fx
    target = req.target_margin if req.target_margin is not None else cfg.target_margin
    fx_list = req.fx_scenarios if req.fx_scenarios is not None else cfg.scenarios.fx_rates
    growth_list = req.growth_scenarios if req.growth_scenarios is not None else cfg.scenarios.payroll_growth

    labour, overhead = _grown(req, req.payroll_growth)
    tools = req.cost.tools_egp
    revenue = req.price_usd * fx
    cost = cost_at(labour, overhead, tools, fx, fx, req.indexation_share, req.indexation_mode)
    margin = revenue - cost
    margin_pct = margin / revenue

    be = break_even_rate(req, fx, req.payroll_growth)
    tr = break_even_rate(req, fx, req.payroll_growth, target)
    cushion = None if be is None else ONE - be / fx

    grid: list[GridCell] = []
    for growth in growth_list:
        gl, go = _grown(req, growth)
        for rate in fx_list:
            c = cost_at(gl, go, tools, rate, fx, req.indexation_share, req.indexation_mode)
            rev = req.price_usd * rate
            pct = (rev - c) / rev
            grid.append(GridCell(fx_rate=rate, payroll_growth=growth, margin_pct=_r(pct), target_met=pct >= target))

    messages: list[str] = []
    if be is None:
        messages.append("No break-even rate exists: the indexed share of pay costs more than the price brings in.")
    elif cushion is not None and cushion < 0:
        messages.append("The contract already loses money at today's rate.")
    elif margin_pct < target:
        messages.append("Margin is below the target at today's rate. Raise the price or trim the scope.")
    if req.indexation_share > 0 and req.indexation_mode == "one_way":
        messages.append("One-way indexation: pay never falls if the pound strengthens, so the break-even rate shown ignores indexation below today's rate.")
    return BreakEvenResult(
        fx_rate=fx, revenue_egp=_m(revenue), total_cost_egp=_m(cost), margin_egp=_m(margin), margin_pct=_r(margin_pct),
        target_margin=target, target_met=margin_pct >= target,
        break_even_rate=None if be is None else _m(be), target_rate=None if tr is None else _m(tr),
        cushion=None if cushion is None else _r(cushion), grid=grid, messages=messages,
    )
