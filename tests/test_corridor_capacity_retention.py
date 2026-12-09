from decimal import Decimal as D

from app.schemas.engines import CapacityRequest, CorridorRequest, CostLines, RetentionRequest, StartupRequest
from app.services.capacity import capacity_floor, hiring_step_cost
from app.services.corridor import price_corridor
from app.services.retention import retention_plan
from app.services.startup import unit_economics

COST = CostLines(labour_egp=D(321344), overhead_egp=D(106195), tools_egp=D(24000))  # EGP 451,539 in total
SENIOR_HOURLY = D("60331.25") / 113  # 533.90 EGP


def corridor(cfg, **kw):
    base = dict(total_cost_egp=D(451539), fx_rate=D(55), hours=D(1000))
    base.update(kw)
    return price_corridor(CorridorRequest(**base), cfg, SENIOR_HOURLY)


# ---------------- corridor ----------------
def test_floor_and_break_even_prices(cfg):
    r = corridor(cfg)
    assert r.break_even_price_usd == D("8209.80")  # 451,539 / 55
    assert r.floor_price_usd == D("12630.46") and r.floor_price_rounded_usd == D(12700)  # / (0.65 x 55)


def test_ceiling_is_the_lowest_candidate(cfg):
    assert corridor(cfg).ceiling_usd == D("49000.00")  # 1,000 h x USD 49
    r = corridor(cfg, client_budget_usd=D(24000))
    assert r.ceiling_usd == D("24000.00") and r.ceiling_source == "client budget"
    assert (r.market_low_usd, r.market_mid_usd) == (D("25000.00"), D("37000.00"))


def test_target_price_follows_the_position(cfg):
    low = corridor(cfg, client_budget_usd=D(24000), position=D(0))
    high = corridor(cfg, client_budget_usd=D(24000), position=D(1))
    assert low.target_price_usd == low.floor_price_usd and high.target_price_usd == D("24000.00")


def test_bid_test_at_the_floor_and_at_24000(cfg):
    at_floor = corridor(cfg, client_budget_usd=D(24000), position=D(0))
    assert abs(at_floor.bid_cost_egp - D("17619")) <= D(1)  # 33 h x 533.90
    assert abs(at_floor.min_win_probability - D("0.0725")) <= D("0.001")  # 17,619 / 243,136
    r = corridor(cfg, client_budget_usd=D(24000), position=D(1))
    assert r.margin_egp_at_test_price == D("868461.00")
    assert abs(r.min_win_probability - D("0.0203")) <= D("0.0005")
    assert abs(r.expected_value_egp - D("321081")) <= D(2)  # 39% x 868,461 - 17,619
    assert r.hours_of_senior_time_per_win == D("84.62")  # 33 / 0.39


def test_a_ceiling_below_the_floor_means_no_profitable_price(cfg):
    r = corridor(cfg, client_budget_usd=D(5000))
    assert r.no_profitable_price and r.target_price_usd is None and any("no profitable price" in m for m in r.messages)


def test_without_hours_or_budget_there_is_no_ceiling(cfg):
    r = corridor(cfg, hours=None)
    assert r.ceiling_usd is None and r.target_price_usd is None and any("No ceiling" in m for m in r.messages)


def test_the_floor_is_never_below_break_even(cfg):
    for margin in ("0", "0.2", "0.35", "0.6"):
        r = corridor(cfg, target_margin=D(margin))
        assert r.floor_price_usd >= r.break_even_price_usd


# ---------------- capacity ----------------
def capacity(cfg, **kw):
    base = dict(engineers=10, hours=D(1000), delivery_months=D(4), cost=COST, fx_rate=D(55))
    base.update(kw)
    return capacity_floor(CapacityRequest(**base), cfg, D("36131.25"))


def test_idle_capacity_covers_the_whole_contract(cfg):
    r = capacity(cfg, utilization_now=D("0.55"))
    assert r.idle_hours_per_month == D("334.00") and r.needed_hours_per_month == D("250.00") and r.idle_share == D(1)
    assert r.labour_counted_egp == D("160672.00")  # 321,344 x (1 - 0.5)
    assert abs(r.bench_floor_usd - D("8136")) <= D("0.5") and abs(r.full_floor_usd - D("12630.46")) <= D("0.01")


def test_guardrail_fires_when_the_bench_floor_is_below_break_even(cfg):
    r = capacity(cfg, utilization_now=D("0.55"))
    assert r.break_even_price_usd == D("8209.80") and r.guardrail_triggered
    assert any("deliberate loss" in m for m in r.messages)


def test_hiring_step_cost(cfg):
    assert hiring_step_cost(D("36131.25"), cfg) == D("72262.50")  # 1 month + 2 months at half productivity


def test_benchmark_utilization_covers_about_half(cfg):
    r = capacity(cfg)  # starting value 67.6% against a 75% target
    assert r.idle_hours_per_month == D("123.58") and abs(r.idle_share - D("0.4943")) <= D("0.0001")
    assert r.full_floor_usd > capacity(cfg, utilization_now=D("0.55")).full_floor_usd  # the rest needs a hire


def test_no_idle_capacity_means_full_cost_plus_a_hire(cfg):
    r = capacity(cfg, utilization_now=D("0.75"))
    assert r.idle_share == 0 and r.bench_floor_usd == D("12630.46")
    assert r.full_floor_usd > r.bench_floor_usd


def test_displaced_margin_can_be_cheaper_than_hiring(cfg):
    cheap = capacity(cfg, utilization_now=D("0.75"), displaced_margin_egp=D(10000))
    assert cheap.full_floor_usd < capacity(cfg, utilization_now=D("0.75")).full_floor_usd


def test_a_price_below_break_even_trips_the_guardrail(cfg):
    assert capacity(cfg, utilization_now=D("0.75"), price_usd=D(7000)).guardrail_triggered


# ---------------- retention ----------------
def retention(cfg, **kw):
    base = dict(engineers=10, annual_payroll_egp=D(1500000), payroll_month_egp=D(363119), revenue_month_egp=D(1864500))
    base.update(kw)
    return retention_plan(RetentionRequest(**base), cfg)


def test_break_even_departures(cfg):
    r = retention(cfg, budget_egp=D(75000))
    assert r.replacement_cost_per_leaver_egp == D("120000.00") and r.breakeven_departures_prevented == D("0.6250")
    assert r.breakeven_share_of_expected == D("0.6250") and r.plausible is False  # more than the 30% assumed


def test_replacement_cost_range(cfg):
    assert abs(retention(cfg, budget_egp=D(75000), replacement_cost_factor=D("0.33")).breakeven_departures_prevented - D("1.5152")) <= D("0.001")
    assert abs(retention(cfg, budget_egp=D(75000), replacement_cost_factor=D("1.5")).breakeven_departures_prevented - D("0.3333")) <= D("0.001")


def test_the_budget_cap_is_effect_times_turnover_times_replacement_cost(cfg):
    r = retention(cfg)
    assert r.budget_cap_rate == D("0.0240") and r.annual_budget_egp == D("36000.00")
    assert r.breakeven_share_of_expected == D("0.3000") and r.plausible is True


def test_indexation_windfall_sharing(cfg):
    full = retention(cfg, indexation_share=D(1), fx_change=D("0.10"))
    assert full.windfall_month_egp == D("186450.00") and abs(full.indexation_cost_month_egp - D("36311.90")) <= D("0.01")
    assert abs(full.engineers_share_of_windfall - D("0.1948")) <= D("0.0002")
    half = retention(cfg, indexation_share=D("0.5"))
    assert abs(half.engineers_share_of_windfall - D("0.0974")) <= D("0.0002")


def test_the_largest_indexation_share_within_the_cap(cfg):
    r = retention(cfg)
    assert abs(r.max_indexation_share - D("0.5135")) <= D("0.0003")  # 10% / 19.475%
    assert abs(r.engineers_share_of_windfall - D("0.10")) <= D("0.0005")  # default uses the largest share


def test_break_even_scales_linearly_with_the_budget(cfg):
    a = retention(cfg, budget_egp=D(50000)).breakeven_departures_prevented
    b = retention(cfg, budget_egp=D(100000)).breakeven_departures_prevented
    assert abs(b - 2 * a) <= D("0.0002")


# ---------------- our own company ----------------
def test_unit_economics(cfg):
    r = unit_economics(StartupRequest(), cfg)
    assert r.contribution_margin_usd == D("191.50") and r.expected_lifetime_months == D("28.57")
    assert r.lifetime_value_usd == D("5471.43") and r.cac_usd == D("2106.50") and r.ltv_to_cac == D("2.60")
    assert r.break_even_customers == D("15.67")
    assert [c.break_even_customers for c in r.sensitivity] == [D("7.83"), D("15.67"), D("31.33")]
    assert any("below the common target" in m for m in r.messages)


def test_a_variable_cost_above_the_price_is_flagged(cfg):
    r = unit_economics(StartupRequest(price_usd=D(10), variable_cost_usd=D(12)), cfg)
    assert any("loses money" in m for m in r.messages)
