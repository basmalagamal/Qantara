"""Opportunity 3: price corridor and the bid test.

    break-even price = cost / rate
    floor price      = cost / ((1 - target margin) x rate)
    ceiling          = lowest of: client budget (confirmed), hours x high market rate, past accepted price
    target price     = floor + position x (ceiling - floor)
    bid cost         = bid hours x senior hourly cost
    minimum win probability = bid cost / margin in EGP at the test price
    expected value   = win rate x margin - bid cost
"""
from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal

from app.core.config import PricingConfig
from app.schemas.engines import CorridorRequest, CorridorResult

CENT = Decimal("0.01")
BASIS = Decimal("0.0001")


def _m(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def round_up_100(x: Decimal) -> Decimal:
    return Decimal(math.ceil(x / 100) * 100)


def price_corridor(req: CorridorRequest, cfg: PricingConfig, senior_hourly_cost: Decimal) -> CorridorResult:
    fx = req.fx_rate if req.fx_rate is not None else cfg.default_fx
    margin = req.target_margin if req.target_margin is not None else cfg.target_margin
    cc = cfg.corridor
    low = req.rate_low_usd or cc.rate_low_usd
    mid = req.rate_mid_usd or cc.rate_mid_usd
    high = req.rate_high_usd or cc.rate_high_usd
    bid_hours = req.bid_hours or cc.bid_hours
    win_rate = req.win_rate or cc.win_rate
    senior = req.senior_hourly_cost_egp or senior_hourly_cost

    break_even = req.total_cost_egp / fx
    floor = req.total_cost_egp / ((Decimal(1) - margin) * fx)

    market_low = market_mid = market_high = None
    candidates: dict[str, Decimal] = {}
    if req.hours:
        market_low, market_mid, market_high = req.hours * low, req.hours * mid, req.hours * high
        candidates["market rate (high end)"] = market_high
    if req.client_budget_usd:
        candidates["client budget"] = req.client_budget_usd
    if req.history_price_usd:
        candidates["past accepted price"] = req.history_price_usd

    messages: list[str] = []
    ceiling = ceiling_source = None
    if candidates:
        ceiling_source, ceiling = min(candidates.items(), key=lambda kv: kv[1])
    else:
        messages.append("No ceiling is available. Give the hours, a confirmed client budget, or a past price.")

    no_profit = ceiling is not None and ceiling < floor
    target = None
    if ceiling is not None and not no_profit:
        target = floor + req.position * (ceiling - floor)
    if no_profit:
        messages.append(f"The ceiling ({ceiling_source}) is below the floor, so no profitable price exists at this cost.")
    elif ceiling is not None and ceiling_source == "market rate (high end)":
        messages.append("The ceiling comes from advertised market rates, which are not rates actually collected.")

    test_price = target if target is not None else floor
    margin_egp = test_price * fx - req.total_cost_egp
    margin_pct = margin_egp / (test_price * fx)
    bid_cost = bid_hours * senior
    min_win = bid_cost / margin_egp if margin_egp > 0 else None
    expected = win_rate * margin_egp - bid_cost
    if min_win is not None and min_win > win_rate:
        messages.append("Your win rate is below the minimum needed. Do not bid at this price.")
    return CorridorResult(
        fx_rate=fx, break_even_price_usd=_m(break_even), floor_price_usd=_m(floor), floor_price_rounded_usd=round_up_100(floor),
        market_low_usd=None if market_low is None else _m(market_low), market_mid_usd=None if market_mid is None else _m(market_mid),
        market_high_usd=None if market_high is None else _m(market_high),
        ceiling_usd=None if ceiling is None else _m(ceiling), ceiling_source=ceiling_source, no_profitable_price=no_profit,
        target_price_usd=None if target is None else _m(target), test_price_usd=_m(test_price),
        margin_egp_at_test_price=_m(margin_egp), margin_pct_at_test_price=margin_pct.quantize(BASIS, rounding=ROUND_HALF_UP),
        bid_cost_egp=_m(bid_cost), min_win_probability=None if min_win is None else min_win.quantize(BASIS, rounding=ROUND_HALF_UP),
        expected_value_egp=_m(expected), hours_of_senior_time_per_win=_m(bid_hours / win_rate), messages=messages,
    )
