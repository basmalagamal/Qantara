"""Opportunity 4: capacity-aware price floor.

If engineers are already paid and idle, part of the labour is not really spent by taking the contract.
    idle hours per month = engineers x available hours x (target - current utilization), never below 0
    idle share           = min(1, idle hours / hours needed per month)
    labour counted       = labour x (1 - bench factor x idle share)
    bench floor          = (labour counted + overhead + tools) / ((1 - margin) x rate)
    full floor           = (full cost + hiring step or displaced margin, only if idle share < 1) / ((1 - margin) x rate)
Guardrail: a bench floor below break-even is a deliberate loss on paper and needs approval.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from app.core.config import PricingConfig
from app.schemas.engines import CapacityRequest, CapacityResult

ONE = Decimal(1)
CENT = Decimal("0.01")
BASIS = Decimal("0.0001")


def _m(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def hiring_step_cost(monthly_cost: Decimal, cfg: PricingConfig) -> Decimal:
    cc = cfg.capacity
    return monthly_cost * (cc.recruiting_months + cc.ramp_months * (ONE - cc.ramp_productivity))


def capacity_floor(req: CapacityRequest, cfg: PricingConfig, default_hire_monthly_cost: Decimal) -> CapacityResult:
    fx = req.fx_rate if req.fx_rate is not None else cfg.default_fx
    margin = req.target_margin if req.target_margin is not None else cfg.target_margin
    cc = cfg.capacity
    available = req.available_hours_per_month or cfg.rate_card.available_hours_per_month
    u_now = req.utilization_now if req.utilization_now is not None else cc.utilization_now
    u_target = req.utilization_target if req.utilization_target is not None else cc.utilization_target
    d = req.bench_factor if req.bench_factor is not None else cfg.policy.bench_factor
    hire_cost = req.hire_monthly_cost_egp or default_hire_monthly_cost

    idle = max(Decimal(0), req.engineers * available * (u_target - u_now))
    needed = req.hours / req.delivery_months
    share = min(ONE, idle / needed)
    c = req.cost
    full_cost = c.labour_egp + c.overhead_egp + c.tools_egp
    divisor = (ONE - margin) * fx

    labour_counted = c.labour_egp * (ONE - d * share)
    bench_floor = (labour_counted + c.overhead_egp + c.tools_egp) / divisor
    step = hiring_step_cost(hire_cost, cfg)
    addition = Decimal(0)
    if share < ONE:
        addition = min(step, req.displaced_margin_egp) if req.displaced_margin_egp is not None else step
    full_floor = (full_cost + addition) / divisor
    break_even = full_cost / fx

    guardrail = bench_floor < break_even or (req.price_usd is not None and req.price_usd < break_even)
    messages: list[str] = []
    if share >= ONE:
        messages.append("Idle capacity covers the whole contract.")
    elif share > 0:
        messages.append(f"Idle capacity covers about {share:.0%} of the contract. The rest needs a hire or displaces other work.")
    else:
        messages.append("The team has no idle capacity, so the full floor applies, including the cost of a hire.")
    if guardrail:
        messages.append("The bench floor is below break-even. Taking this price is a deliberate loss on paper and needs approval.")
    return CapacityResult(
        idle_hours_per_month=_m(idle), needed_hours_per_month=_m(needed), idle_share=share.quantize(BASIS, rounding=ROUND_HALF_UP),
        labour_counted_egp=_m(labour_counted), break_even_price_usd=_m(break_even), full_floor_usd=_m(full_floor),
        bench_floor_usd=_m(bench_floor), hiring_step_cost_egp=_m(step), guardrail_triggered=guardrail, messages=messages,
    )
