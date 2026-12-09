"""Financial correctness: the FX scenario grid on the scoped project cost (bug fix), and company-level overrides."""
from decimal import Decimal as D

from fastapi.testclient import TestClient

from app.core.config import get_pricing_config
from app.db.models import Company
from app.main import app
from app.services.company_intel import company_pricing_config, financials, CostAssumptions
from tests.conftest import golden_config


def hand_cost(hours: D) -> D:
    """Independent hand calculation of the golden rate card (defaults in RateCard/OverheadCfg)."""
    monthly = {"junior": D(16000), "mid": D(30000), "senior": D(52000)}
    mix = {"junior": D("0.3"), "mid": D("0.5"), "senior": D("0.2")}
    # social insurance 18.75% on pay capped at EGP 16,700; other on-costs 10% of pay; 113 billable hours
    hourly = {k: (g + D("0.1875") * min(g, D(16700)) + D("0.10") * g) / D(113) for k, g in monthly.items()}
    blended = sum(mix[k] * hourly[k] for k in mix)
    return hours * blended * (1 + D("0.685")) + D(24000)


def test_hand_cost_matches_expected_value():
    assert abs(hand_cost(D(1000)) - D("565464.7")) < D("1")


def test_scenario_grid_uses_scoped_cost():
    app.dependency_overrides[get_pricing_config] = golden_config
    try:
        c = TestClient(app)
        base = {"price_usd": 20000, "fx_rate": 55, "payroll_increase": 0}
        scoped = c.post("/api/v1/quotes/scenarios", json=base | {"hours": 1000}).json()
        bigger = c.post("/api/v1/quotes/scenarios", json=base | {"hours": 1500}).json()
        legacy = c.post("/api/v1/quotes/scenarios", json=base).json()
    finally:
        app.dependency_overrides.clear()
    cell = next(x for x in scoped if x["fx_rate"] == 55 and x["payroll_increase"] == 0)
    revenue = D(20000) * D(55)
    expected = (revenue - hand_cost(D(1000))) / revenue
    assert abs(D(str(cell["margin_pct"])) - expected) < D("0.0001")
    # more scoped hours -> lower margin in every cell; the old flat base ignores hours entirely
    assert all(b["margin_pct"] < s["margin_pct"] for s, b in zip(scoped, bigger))
    assert [x["margin_pct"] for x in legacy] != [x["margin_pct"] for x in scoped]
    # payroll growth applies to labour+overhead, not tools: check the +30% / -10% FX corner by hand
    corner = next(x for x in scoped if x["payroll_increase"] == 0.3 and x["fx_rate"] == 49.5)
    rev = D(20000) * D("49.5")
    var = hand_cost(D(1000)) - D(24000)
    exp = (rev - var * D("1.3") - D(24000)) / rev
    assert abs(D(str(corner["margin_pct"])) - exp) < D("0.0001")


def test_company_overrides_and_labels():
    base = golden_config()
    cfg, ca, used = company_pricing_config(base, {"avg_monthly_cost_mid": 40000, "target_margin": 0.25,
                                                  "fx_rate": 50, "confirmed": True})
    assert cfg.rate_card.monthly_gross_egp["mid"] == D(40000) and cfg.target_margin == D("0.25")
    assert cfg.default_fx == D(50) and cfg.rate_card.confirmed is True
    assert set(used) == {"avg_monthly_cost_mid", "target_margin", "fx_rate"}
    # untouched global config (no cross-company leakage through shared objects)
    assert base.rate_card.monthly_gross_egp["mid"] == D(30000)


def test_financials_relationships():
    cfg, ca, _ = company_pricing_config(golden_config(), {})
    f = financials({"optimistic": 800, "expected": 1000, "pessimistic": 1300}, 20, cfg, ca, None)
    assert f["assumptions_status"] == "unverified"
    be, mn = f["break_even_price_usd"], f["minimum_price_usd"]
    assert be["low"] <= be["expected"] <= be["high"] and mn["low"] <= mn["expected"] <= mn["high"]
    assert be["expected"] < mn["expected"] == f["suggested_price_usd"]
    # delivery cost = hand cost with the default 10% payroll increase on labour + overhead
    exp_cost = (hand_cost(D(1000)) - D(24000)) * D("1.1") + D(24000)
    assert abs(D(str(f["delivery_cost"])) - exp_cost) < D("0.05")
    # at the suggested price, the margin reaches the target (price is rounded up to the next 100)
    assert f["expected_margin_pct"] >= float(cfg.target_margin)
    assert abs(f["break_even_fx"] - float(exp_cost / D(str(f["suggested_price_usd"])))) < 1e-3
    assert len(f["fx_scenarios"]) == 9


def test_invalid_team_mix_is_rejected(market):
    c = market.register("company", "mix@example.com")
    r = c.put("/api/v1/company/cost-assumptions", json={"mix_junior": 0.5, "mix_mid": 0.5, "mix_senior": 0.5})
    assert r.status_code == 422 and r.json()["detail"] == "team_mix_must_sum_to_1"
    assert c.put("/api/v1/company/cost-assumptions", json={"mix_junior": 0.2, "mix_mid": 0.5, "mix_senior": 0.3}).status_code == 200
    assert c.put("/api/v1/company/cost-assumptions", json={"salary_of_bob": 1}).status_code == 422  # no personal data
    d = c.get("/api/v1/company/cost-assumptions").json()
    assert d["defaults_status"] == "unverified_placeholder" and d["values"]["mix_mid"] == 0.5


def test_cost_assumptions_schema_has_no_individual_fields():
    fields = set(CostAssumptions.model_fields)
    assert not any(w in f for f in fields for w in ("employee", "person", "salary", "name"))
    assert {c.name for c in Company.__table__.columns} >= {"cost_assumptions"}
