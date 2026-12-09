"""Hand-calculated with the golden rate card (scenario B pay, 18.75% insurance capped at EGP 16,700, 10% other on-costs,
113 billable hours a month, overhead 68.5% of labour, tools EGP 24,000).

Employer cost per month: junior 16,000 + 3,000 + 1,600 = 20,600 ; mid 30,000 + 3,131.25 + 3,000 = 36,131.25 ;
senior 52,000 + 3,131.25 + 5,200 = 60,331.25. Blended with a 30/50/20 mix = 36,311.875 per month = 321.344 EGP per hour.
"""
from decimal import Decimal as D

import pytest
from pydantic import ValidationError

from app.core.config import PricingConfig
from app.schemas.costing import HoursQuoteRequest
from app.schemas.quote import QuoteRequest
from app.services.costing import (
    blended_hourly_cost, contract_cost, duration_weeks, employer_cost_per_month, engineers_needed,
    level_hourly_costs, minimum_price_usd, overhead_per_hour, quote_from_hours,
)
from app.services.pricing import price_quote


def req(**kw):
    base = dict(hours=D(1000), fx_rate=D(55), payroll_increase=D("0.10"))
    base.update(kw)
    return HoursQuoteRequest(**base)


def test_employer_cost_uses_the_insurance_cap(cfg):
    rc = cfg.rate_card
    assert employer_cost_per_month(D(16000), rc) == D("20600")  # 18.75% of 16,000 is 3,000, under the cap
    assert employer_cost_per_month(D(30000), rc) == D("36131.25")  # insurance stops at 18.75% of 16,700
    assert employer_cost_per_month(D(52000), rc) == D("60331.25")


def test_burden_falls_as_pay_rises(cfg):
    rc = cfg.rate_card
    low = employer_cost_per_month(D(16000), rc) / 16000
    high = employer_cost_per_month(D(52000), rc) / 52000
    assert low > high  # 1.2875 against about 1.16


def test_hourly_costs(cfg):
    hourly = level_hourly_costs(cfg.rate_card)
    assert round(hourly["junior"], 2) == D("182.30") and round(hourly["senior"], 2) == D("533.90")
    assert round(blended_hourly_cost(cfg.rate_card), 3) == D("321.344")


def test_overhead_is_a_ratio_of_labour_by_default(cfg):
    assert round(overhead_per_hour(cfg), 2) == D("220.12")  # 0.685 x 321.344


def test_overhead_can_be_typed_as_a_monthly_amount(cfg):
    typed = cfg.model_copy(update={"overhead": cfg.overhead.model_copy(update={"monthly_egp": D(120000)})})
    assert round(overhead_per_hour(typed), 2) == D("106.19")  # 120,000 / (10 engineers x 113 hours)


def test_contract_cost_and_growth(cfg):
    c = contract_cost(D(1000), cfg)
    assert round(c.labour) == 321344 and round(c.overhead) == 220121 and c.tools == D(24000)
    assert round(c.total) == 565465
    # growth of 10% lifts labour and overhead, not tools: (321,344 + 220,121) x 1.1 + 24,000
    assert round(c.total_with_growth(D("0.10"))) == 619611


def test_duration_and_team_size_are_computed(cfg):
    assert duration_weeks(D(1000), 4, D(40)) == 7  # 1000 / 160 = 6.25
    assert engineers_needed(D(1000), 16, D(40)) == 2  # 1000 / 640 = 1.56


def test_minimum_prices_for_a_range_of_hours(cfg):
    # 1000 h: cost with +10% payroll 619,611 / 0.65 / 55 = USD 17,332 -> 17,400. Break-even 619,611 / 55 -> 11,266 -> 11,300
    r = quote_from_hours(req(hours_low=D(800), hours_high=D(1400)), cfg)
    assert (r.minimum_price_usd.low, r.minimum_price_usd.expected, r.minimum_price_usd.high) == (D(14000), D(17400), D(24000))
    assert (r.breakeven_price_usd.low, r.breakeven_price_usd.expected, r.breakeven_price_usd.high) == (D(9100), D(11300), D(15600))


def test_the_minimum_price_really_reaches_the_target_margin(cfg):
    c = contract_cost(D(1000), cfg)
    exact = minimum_price_usd(c, D("0.10"), D(55), cfg, cfg.target_margin)
    q = price_quote(QuoteRequest(price_usd=exact, fx_rate=D(55), payroll_increase=D("0.10")), cfg,
                    labour_egp=c.labour, tools_egp=c.tools, overhead_egp=c.overhead_with_growth(D("0.10")))
    assert abs(q.margin_pct - cfg.target_margin) <= D("0.0001")


def test_team_and_duration(cfg):
    r = quote_from_hours(req(), cfg)
    assert (r.engineers, r.duration_weeks) == (4, 7)
    assert (quote_from_hours(req(duration_weeks=16), cfg).engineers, quote_from_hours(req(engineers=2), cfg).duration_weeks) == (2, 13)


def test_full_quote_at_a_price(cfg):
    # revenue 36,000 x 55 = 1,980,000 ; labour 353,478 ; overhead 242,133 ; tools 24,000 ; total 619,611
    # margin 1,360,389 (68.71%) ; surplus over 35% (693,000) = 667,389 ; pool 30% = 200,217
    r = quote_from_hours(req(price_usd=D(36000)), cfg)
    q = r.quote
    assert q.revenue_egp == D("1980000.00") and q.tools_cost_egp == D("24000.00")
    assert q.total_cost_egp == D("619611.15") and q.margin_egp == D("1360388.85")
    assert q.margin_pct == D("0.6871") and q.retention_pool_egp == D("200216.65")
    assert any("Margin above 60%" in w for w in r.warnings)
    b = q.bar
    assert abs(b.payroll + b.overhead + b.retention_pool + b.kept_margin - 1) <= D("0.0003")


def test_price_below_the_minimum_is_flagged(cfg):
    r = quote_from_hours(req(price_usd=D(9000)), cfg)
    assert any("below the minimum" in w for w in r.warnings)
    assert r.quote.margin_pct < cfg.target_margin


def test_unconfirmed_rate_card_is_always_flagged(cfg):
    r = quote_from_hours(req(), cfg)
    assert r.rate_card_confirmed is False and any("benchmark or placeholder" in w for w in r.warnings)


def test_more_hours_never_lowers_the_minimum_price(cfg):
    prices = [quote_from_hours(req(hours=D(h)), cfg).minimum_price_usd.expected for h in (200, 600, 1000, 3000)]
    assert prices == sorted(prices)


def test_no_minimum_when_the_target_leaves_nothing(cfg):
    r = quote_from_hours(req(), cfg.model_copy(update={"target_margin": D("0.9999")}))
    assert r.minimum_price_usd.expected is not None  # still computable, just very large
    assert r.minimum_price_usd.expected > D(1_000_000)


@pytest.mark.parametrize("bad", [dict(hours=D(0)), dict(hours=D(-5)), dict(fx_rate=D(0)), dict(payroll_increase=D(2)), dict(engineers=0)])
def test_invalid_requests_are_rejected(bad):
    with pytest.raises(ValidationError):
        req(**bad)


def test_engineers_and_duration_cannot_both_be_given():
    with pytest.raises(ValidationError):
        req(engineers=2, duration_weeks=10)


def test_old_quote_path_is_unchanged(cfg):
    q = price_quote(QuoteRequest(price_usd=D(36000), fx_rate=D(55), payroll_increase=D("0.10")), cfg)
    assert q.margin_egp == D("803000.00") and q.tools_cost_egp == D("0.00")


def test_rate_card_must_add_up():
    from app.core.config import RateCard
    with pytest.raises(ValidationError):
        RateCard(team_mix={"junior": D("0.5"), "mid": D("0.5"), "senior": D("0.5")})
