"""Break-even exchange rate and cash curve, hand-calculated.

Cost lines: labour 321,344 + overhead 106,195 + tools 24,000 = EGP 451,539. Price USD 12,000, rate 55.
"""
from decimal import Decimal as D

import pytest
from pydantic import ValidationError

from app.schemas.engines import BreakEvenRequest, CashRequest, CostLines, MilestoneIn
from app.services.cash import cash_curve, delay_months
from app.services.risk import analyze_break_even

COST = CostLines(labour_egp=D(321344), overhead_egp=D(106195), tools_egp=D(24000))


def be(cfg, **kw):
    base = dict(price_usd=D(12000), cost=COST, fx_rate=D(55))
    base.update(kw)
    return analyze_break_even(BreakEvenRequest(**base), cfg)


def test_break_even_rate_and_margin(cfg):
    r = be(cfg)
    assert r.break_even_rate == D("37.63")  # 451,539 / 12,000
    assert abs(r.margin_pct - D("0.3158")) <= D("0.0001")  # (660,000 - 451,539) / 660,000
    assert r.target_rate == D("57.89")  # 451,539 / (12,000 x 0.65)
    assert r.target_met is False  # 31.6% is under the 35% target


def test_the_cushion_equals_the_margin_when_nothing_is_indexed(cfg):
    r = be(cfg)
    assert abs(r.cushion - r.margin_pct) <= D("0.0002")


def test_payroll_growth_raises_the_break_even_rate(cfg):
    assert abs(be(cfg, payroll_growth=D("0.15")).break_even_rate - D("41.65")) <= D("0.01")


def test_overhead_can_follow_payroll(cfg):
    # (321,344 + 106,195) x 1.15 + 24,000 = 515,670.85 -> 42.97
    r = be(cfg, payroll_growth=D("0.15"), overhead_grows_with_payroll=True)
    assert abs(r.break_even_rate - D("42.97")) <= D("0.01")


def test_symmetric_indexation_lowers_the_break_even_rate(cfg):
    assert abs(be(cfg, indexation_share=D("0.5")).break_even_rate - D("32.04")) <= D("0.01")
    assert abs(be(cfg, indexation_share=D("1")).break_even_rate - D("21.14")) <= D("0.01")


def test_one_way_indexation_does_not_help_when_the_pound_strengthens(cfg):
    r = be(cfg, indexation_share=D("0.5"), indexation_mode="one_way")
    assert r.break_even_rate == D("37.63")
    assert any("One-way" in m for m in r.messages)


def test_no_break_even_when_indexed_pay_exceeds_the_price(cfg):
    r = be(cfg, price_usd=D(1000), indexation_share=D(1))
    assert r.break_even_rate is None and any("No break-even" in m for m in r.messages)


def test_scenario_grid_has_nine_cells(cfg):
    r = be(cfg)
    assert len(r.grid) == 9
    cell = next(c for c in r.grid if c.payroll_growth == 0 and c.fx_rate == D(50))
    assert abs(cell.margin_pct - (1 - D("451539") / (D(12000) * 50))) <= D("0.0001")


def test_margin_never_rises_with_payroll_growth_and_never_falls_with_the_rate(cfg):
    margins = [be(cfg, payroll_growth=D(g)).margin_pct for g in ("0", "0.1", "0.2", "0.3")]
    assert margins == sorted(margins, reverse=True)
    by_rate = [be(cfg, fx_rate=D(r)).margin_pct for r in (45, 50, 55, 60)]
    assert by_rate == sorted(by_rate)


def test_a_loss_making_contract_is_reported(cfg):
    r = be(cfg, price_usd=D(5000))
    assert r.cushion < 0 and any("loses money" in m for m in r.messages)


# ---------------- cash curve ----------------
def curve(cfg, **kw):
    base = dict(price_usd=D(24000), total_cost_egp=D(451539), fx_rate=D(55), delay_days=60)
    base.update(kw)
    return cash_curve(CashRequest(**base), cfg)


def test_delay_days_round_up_to_whole_months():
    assert [delay_months(d) for d in (0, 1, 30, 31, 60, 90)] == [0, 1, 1, 2, 2, 3]


def test_a_30_day_delay_never_goes_negative(cfg):
    r = curve(cfg, delay_days=30)
    assert r.funding_gap_egp == 0 and r.negative_months == [] and r.payback_month is None


def test_a_60_day_delay_has_one_gap(cfg):
    r = curve(cfg, delay_days=60)
    assert abs(r.funding_gap_egp - D('112884.75')) <= D('0.01') and r.lowest_month == 1 and r.payback_month == 2


def test_a_90_day_delay_has_two_dips(cfg):
    r = curve(cfg, delay_days=90)
    assert abs(r.funding_gap_egp - D('225769.5')) <= D('0.01') and r.lowest_month == 2 and r.negative_months == [1, 2, 4]
    assert abs(next(row.cumulative_egp for row in r.rows if row.month == 4) - D('-55539.00')) <= D('1')
    assert any("more than once" in m for m in r.messages)


def test_final_cash_is_revenue_minus_costs(cfg):
    for days in (0, 30, 60, 90):
        assert curve(cfg, delay_days=days).final_cash_egp == D("868461.00")  # 24,000 x 55 - 451,539


def test_a_stronger_pound_at_collection_lowers_final_cash(cfg):
    assert curve(cfg, fx_rate_at_collection=D(50)).final_cash_egp == D("748461.00")  # 120,000 less


def test_bad_debt_reduces_the_last_payment(cfg):
    r = curve(cfg, bad_debt_probability=D("0.1"))
    assert r.final_cash_egp == D("736461.00")  # 868,461 - 24,000 x 55 x 10%


def test_cash_gate_balance_is_final_cash_when_positive(cfg):
    assert curve(cfg).retention_gate_balance_egp == D("868461.00")
    assert curve(cfg, price_usd=D(1000)).retention_gate_balance_egp == 0


def test_milestones_must_add_up_to_one():
    with pytest.raises(ValidationError):
        CashRequest(price_usd=D(1000), total_cost_egp=D(1), milestones=[MilestoneIn(month=0, pct=D("0.5"))])
