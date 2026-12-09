"""Opportunity 2: contract cash curve. Profit is not cash.

For each month: inflow = milestone payments collected that month x exchange rate; outflow = that month's cost.
Costs are spread evenly over the delivery months (months 1..D). A client payment delay is rounded up to whole
months (30 days = 1, 60 = 2, 90 = 3). The funding gap is the most negative cumulative cash.
Cash gate: retention bonuses may only use cumulative cash above zero.
"""
from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal

from app.core.config import PricingConfig
from app.schemas.engines import CashRequest, CashResult, CashRow

CENT = Decimal("0.01")


def _m(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def delay_months(days: int) -> int:
    return math.ceil(days / 30) if days > 0 else 0


def cash_curve(req: CashRequest, cfg: PricingConfig) -> CashResult:
    fx = req.fx_rate if req.fx_rate is not None else cfg.default_fx
    fx_c = req.fx_rate_at_collection if req.fx_rate_at_collection is not None else fx
    milestones = req.milestones or [type("M", (), {"month": m.month, "pct": m.pct}) for m in cfg.cash.milestones]
    bad = req.bad_debt_probability if req.bad_debt_probability is not None else cfg.cash.bad_debt_probability
    months_d = req.delivery_months or cfg.cash.delivery_months
    lag = delay_months(req.delay_days)

    inflow: dict[int, Decimal] = {}
    for m in milestones:
        month = m.month + lag
        inflow[month] = inflow.get(month, Decimal(0)) + m.pct * req.price_usd * fx_c
    if bad > 0 and inflow:
        last_ms = max(milestones, key=lambda m: m.month)
        month = last_ms.month + lag
        loss = min(inflow[month], req.price_usd * fx_c * bad)
        inflow[month] -= loss

    monthly_cost = req.total_cost_egp / months_d
    last = max(max(inflow), months_d)
    rows: list[CashRow] = []
    cumulative = Decimal(0)
    for month in range(0, last + 1):
        inflow_m = inflow.get(month, Decimal(0))
        outflow_m = monthly_cost if 1 <= month <= months_d else Decimal(0)
        cumulative += inflow_m - outflow_m
        rows.append(CashRow(month=month, inflow_egp=_m(inflow_m), outflow_egp=_m(outflow_m),
                            net_egp=_m(inflow_m - outflow_m), cumulative_egp=_m(cumulative)))

    lowest_row = min(rows, key=lambda r: r.cumulative_egp)
    lowest = lowest_row.cumulative_egp
    negative = [r.month for r in rows if r.cumulative_egp < 0]
    payback = None
    if lowest < 0:
        payback = next((r.month for r in rows if r.month > lowest_row.month and r.cumulative_egp >= 0), None)
    final = rows[-1].cumulative_egp

    messages: list[str] = []
    if lowest < 0:
        messages.append(
            f"The agency must finance about EGP {abs(lowest):,.0f} before the client pays enough. "
            "Consider a larger first payment, shorter terms, or a cash reserve of that size."
        )
    if len(negative) > 1 and any(b - a > 1 for a, b in zip(negative, negative[1:])):
        messages.append("Cash goes negative more than once: later milestones arrive after new costs.")
    if final < 0:
        messages.append("The contract does not recover its costs in cash.")
    return CashResult(
        delay_days=req.delay_days, delay_months=lag, rows=rows,
        funding_gap_egp=_m(abs(min(lowest, Decimal(0)))), lowest_cumulative_egp=lowest,
        lowest_month=lowest_row.month if lowest < 0 else None, negative_months=negative, payback_month=payback,
        final_cash_egp=final, retention_gate_balance_egp=_m(max(final, Decimal(0))), messages=messages,
    )
