import pytest
from fastapi.testclient import TestClient

from app.core.config import get_pricing_config
from app.main import app
from tests.conftest import golden_config

client = TestClient(app)


@pytest.fixture(autouse=True)
def golden():
    """These tests use fixed numbers, so editing data/config.json cannot break them."""
    app.dependency_overrides[get_pricing_config] = golden_config
    yield
    app.dependency_overrides.clear()


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_defaults_endpoint():
    d = client.get("/api/v1/defaults").json()
    assert d["price_usd"] == 36000 and d["fx_rate"] == 55 and d["target_margin"] == 0.35


def test_quote_endpoint_returns_plain_numbers():
    r = client.post("/api/v1/quotes", json={"price_usd": "36000", "fx_rate": "55", "payroll_increase": "0.10"})
    assert r.status_code == 200
    body = r.json()
    assert body["margin_pct"] == 0.4056  # a number, not a string
    assert body["retention_pool_egp"] == 33000.0
    assert body["target_met"] is True


def test_invalid_quote_returns_422():
    r = client.post("/api/v1/quotes", json={"price_usd": "36000", "fx_rate": "0"})
    assert r.status_code == 422


def test_unknown_field_rejected():
    r = client.post("/api/v1/quotes", json={"price_usd": 1000, "fx_rate": 50, "oops": 1})
    assert r.status_code == 422


def test_scenarios_endpoint():
    r = client.post("/api/v1/quotes/scenarios", json={"price_usd": 36000, "fx_rate": 55})
    assert r.status_code == 200 and len(r.json()) == 9


def test_from_hours_endpoint():
    body = client.post("/api/v1/quotes/from-hours", json={"hours": 1000, "hours_low": 800, "hours_high": 1400, "price_usd": 36000}).json()
    assert body["minimum_price_usd"] == {"low": 14000.0, "expected": 17400.0, "high": 24000.0}
    assert body["blended_hourly_cost_egp"] == 321.34 and body["overhead_per_hour_egp"] == 220.12
    assert body["engineers"] == 4 and body["duration_weeks"] == 7
    assert body["quote"]["retention_pool_egp"] == 200216.65
    assert body["rate_card_confirmed"] is False


def test_from_hours_rejects_engineers_and_duration_together():
    r = client.post("/api/v1/quotes/from-hours", json={"hours": 1000, "engineers": 2, "duration_weeks": 10})
    assert r.status_code == 422
