import json

import pytest
from fastapi.testclient import TestClient

from app.api.rfps import get_llm
from app.core.config import get_pricing_config
from app.main import app
from tests.conftest import golden_config
from tests.fakes import FakeLLM

client = TestClient(app)
V1 = "/api/v1"


@pytest.fixture(autouse=True)
def golden():
    app.dependency_overrides[get_pricing_config] = golden_config
    app.dependency_overrides[get_llm] = lambda: None  # terms use the rules, never a real model
    yield
    app.dependency_overrides.clear()


COST = {"labour_egp": 321344, "overhead_egp": 106195, "tools_egp": 24000}


def test_assumptions_endpoint_lists_every_number_with_its_label():
    rows = client.get(f"{V1}/assumptions").json()
    assert len(rows) >= 30 and {r["label_effective"] for r in rows} <= {"SOURCED", "DERIVED", "KNOB", "YOURS"}
    assert all(r["source_name"] and r["as_of"] for r in rows)


def test_break_even_endpoint():
    r = client.post(f"{V1}/risk/break-even", json={"price_usd": 12000, "cost": COST, "fx_rate": 55}).json()
    assert r["break_even_rate"] == 37.63 and len(r["grid"]) == 9 and r["target_met"] is False


def test_cash_endpoint():
    r = client.post(f"{V1}/cash/curve", json={"price_usd": 24000, "total_cost_egp": 451539, "fx_rate": 55, "delay_days": 90}).json()
    assert round(r["funding_gap_egp"]) in (225769, 225770) and r["final_cash_egp"] == 868461.0


def test_cash_endpoint_rejects_milestones_that_do_not_add_up():
    body = {"price_usd": 1000, "total_cost_egp": 1000, "milestones": [{"month": 0, "pct": 0.5}]}
    assert client.post(f"{V1}/cash/curve", json=body).status_code == 422


def test_corridor_endpoint():
    r = client.post(f"{V1}/pricing/corridor", json={"total_cost_egp": 451539, "fx_rate": 55, "hours": 1000, "client_budget_usd": 24000}).json()
    assert r["floor_price_rounded_usd"] == 12700.0 and r["ceiling_source"] == "client budget"


def test_capacity_endpoint():
    body = {"engineers": 10, "hours": 1000, "delivery_months": 4, "cost": COST, "fx_rate": 55, "utilization_now": 0.55}
    r = client.post(f"{V1}/capacity/floor", json=body).json()
    assert r["idle_share"] == 1.0 and r["guardrail_triggered"] is True


def test_retention_endpoint():
    body = {"engineers": 10, "annual_payroll_egp": 1500000, "payroll_month_egp": 363119, "revenue_month_egp": 1864500, "budget_egp": 75000}
    r = client.post(f"{V1}/retention/plan", json=body).json()
    assert r["breakeven_departures_prevented"] == 0.625 and r["plausible"] is False


def test_retention_rejects_two_budgets():
    body = {"engineers": 10, "annual_payroll_egp": 1500000, "payroll_month_egp": 1, "revenue_month_egp": 2, "budget_egp": 1, "budget_rate": 0.1}
    assert client.post(f"{V1}/retention/plan", json=body).status_code == 422


def test_startup_endpoint():
    r = client.post(f"{V1}/startup/unit-economics", json={}).json()
    assert r["lifetime_value_usd"] == 5471.43 and r["break_even_customers"] == 15.67


def test_deals_analyze_returns_everything():
    r = client.post(f"{V1}/deals/analyze", json={"hours": 1087, "hours_low": 738, "hours_high": 1610, "fx_rate": 55.75})
    assert r.status_code == 200
    d = r.json()
    assert {"risk", "cash", "corridor", "capacity", "retention", "assumptions", "warnings", "minimum_price_usd"} <= set(d)
    assert len(d["cash"]) == 3 and d["retention"]["budget_cap_rate"] == 0.024


@pytest.mark.parametrize("bad", [{}, {"hours": 0}, {"hours": 10, "fx_rate": 0}, {"hours": 10, "unknown": 1}, {"hours": 10, "payroll_growth": 5}])
def test_deals_analyze_rejects_bad_input(bad):
    assert client.post(f"{V1}/deals/analyze", json=bad).status_code == 422


def test_terms_endpoint_uses_rules_without_a_model():
    r = client.post(f"{V1}/rfps/terms", json={"rfp_id": "rfp_1"}).json()
    assert r["source"] == "rules" and any(t["name"] == "budget" and t["needs_confirmation"] for t in r["terms"])


def test_terms_endpoint_drops_invented_quotes():
    reply = json.dumps({"budget_quote": "The budget is USD 1 million.", "validity_quote": None, "payment_terms_quote": None, "tender_type_quote": None})
    app.dependency_overrides[get_llm] = lambda: FakeLLM([reply])
    r = client.post(f"{V1}/rfps/terms", json={"rfp_id": "rfp_1"}).json()
    assert r["source"] == "gemini" and r["terms"] == [] and any("dropped" in w for w in r["warnings"])


def test_terms_endpoint_errors():
    assert client.post(f"{V1}/rfps/terms", json={"rfp_id": "missing"}).status_code == 404
    assert client.post(f"{V1}/rfps/terms", json={}).status_code == 422


def test_the_web_page_is_served():
    page = client.get("/app/")
    assert page.status_code == 200 and "Export Deal Desk" in page.text and "/deals/analyze" in page.text
    assert client.get("/", follow_redirects=False).status_code in (302, 307)
