import copy
import json
from datetime import date
from decimal import Decimal as D

import pytest

from app.core.config import load_raw_config
from app.schemas.deals import DealRequest
from app.services.assumptions import build_views, get_by_path, load_registry
from app.services.deals import analyze_deal, rate_age_days
from app.services.extraction import extract_terms, find_by_rules, parse_term, quote_in_rfp
from app.services.rfp import load_rfp
from tests.conftest import DATA
from tests.fakes import FakeLLM

REGISTRY = load_registry(DATA / "assumptions.json")
RAW = load_raw_config(DATA / "config.json")


# ---------------- registry ----------------
def test_every_registry_key_exists_in_the_shipped_config():
    for entry in REGISTRY:
        get_by_path(RAW, entry.key)  # raises KeyError if the registry has drifted from the config


def test_the_shipped_config_uses_the_benchmark_defaults():
    views = build_views(REGISTRY, RAW)
    assert all(v.label_effective == v.label for v in views)


def test_a_changed_value_is_shown_as_yours():
    changed = copy.deepcopy(RAW)
    changed["rate_card"]["other_on_costs_pct"] = 0.2
    yours = [v for v in build_views(REGISTRY, changed) if v.label_effective == "YOURS"]
    assert [v.key for v in yours] == ["rate_card.other_on_costs_pct"]


def test_every_sourced_entry_names_a_source_and_a_date():
    for e in REGISTRY:
        assert e.source_name and e.as_of
        assert e.label in {"SOURCED", "DERIVED", "KNOB"}


def test_unknown_key_raises():
    with pytest.raises(KeyError):
        get_by_path(RAW, "rate_card.nope")


# ---------------- extraction ----------------
SAMPLE = (
    "1. Background\n1.1 We need a delivery tracking system for our fleet.\n\n"
    "9.2 Indicative budget: USD 30,000 to 45,000, fixed price, payable in milestones.\n\n"
    "Payment shall be made within 30 days after acceptance of invoices.\n\n"
    "Proposals must remain valid for 90 days after the deadline.\n\n"
    "The contract will be awarded to the lowest price among technically qualified bidders.\n"
)


def test_rules_find_the_four_kinds_of_terms():
    found = find_by_rules(SAMPLE)
    assert "USD 30,000" in found["budget"] and "30 days" in found["payment_terms"]
    assert "90 days" in found["validity"] and "lowest price" in found["tender_type"]


def test_parsing_reads_numbers_by_code():
    assert parse_term("budget", "Indicative budget: USD 30,000 to 45,000") == {"low_usd": 30000.0, "high_usd": 45000.0}
    assert parse_term("budget", "Budget of $12,500.") == {"low_usd": 12500.0, "high_usd": None}
    assert "note" in parse_term("budget", "Budget of SAR 100,000")  # other currencies are not converted
    assert parse_term("payment_terms", "paid within 30 days") == {"payment_days": 30}
    assert parse_term("validity", "valid for 90 calendar days") == {"validity_days": 90}
    assert parse_term("tender_type", "awarded to the lowest price") == {"type": "lowest_price"}
    assert parse_term("tender_type", "awarded on best value") == {"type": "best_value"}


def test_quote_must_appear_word_for_word():
    assert quote_in_rfp("Proposals must remain valid for 90 days", SAMPLE)
    assert quote_in_rfp("proposals  must remain\nvalid for 90 DAYS", SAMPLE)  # spaces and capitals do not matter
    assert not quote_in_rfp("Proposals must remain valid for 120 days", SAMPLE)
    assert not quote_in_rfp("", SAMPLE)


def test_rules_outcome_needs_confirmation():
    out = extract_terms(SAMPLE, None)
    assert out.source == "rules" and len(out.terms) == 4
    assert all(t.needs_confirmation and t.verified for t in out.terms)
    assert {t.name: t.value for t in out.terms}["validity"] == {"validity_days": 90}


def test_model_quotes_are_verified_and_invented_ones_dropped():
    reply = json.dumps({
        "budget_quote": "9.2 Indicative budget: USD 30,000 to 45,000, fixed price, payable in milestones.",
        "validity_quote": "Proposals must remain valid for 180 days.",  # not in the RFP
        "payment_terms_quote": None, "tender_type_quote": None,
    })
    out = extract_terms(SAMPLE, FakeLLM([reply]))
    assert out.source == "gemini" and [t.name for t in out.terms] == ["budget"]
    assert out.terms[0].value["high_usd"] == 45000.0
    assert any("validity" in w and "dropped" in w for w in out.warnings)


def test_the_sample_rfp_budget_is_found():
    out = extract_terms(load_rfp("rfp_1", DATA), None)
    budget = next(t for t in out.terms if t.name == "budget")
    assert budget.value == {"low_usd": 30000.0, "high_usd": 45000.0}


def test_text_without_terms_gives_nothing():
    assert extract_terms("A short note about nothing in particular, with no money or dates at all.", None).terms == []


# ---------------- orchestrator ----------------
def deal(cfg, **kw):
    base = dict(hours=D(1087), hours_low=D(738), hours_high=D(1610), fx_rate=D("55.75"))
    base.update(kw)
    views = build_views(REGISTRY, RAW)
    return analyze_deal(DealRequest(**base), cfg, views, "2026-12-06", today=date(2026, 12, 6))


def test_one_call_runs_every_tool(cfg):
    r = deal(cfg)
    assert abs(r.costs.total_egp - D("612572")) <= D(2)  # 1,087 h x (321.344 + 220.121) + 24,000
    assert r.price_usd == D("27175")  # hours x the low market rate
    assert abs(r.risk.break_even_rate - D("22.54")) <= D("0.01") and abs(r.risk.margin_pct - D("0.5957")) <= D("0.0005")
    assert [c.delay_days for c in r.cash] == [30, 60, 90]
    assert r.cash[0].funding_gap_egp == 0 and abs(r.cash[1].funding_gap_egp - D("153143")) <= D(2)
    assert abs(r.cash[2].funding_gap_egp - D("306286")) <= D(3)
    assert abs(r.corridor.floor_price_usd - D("16904")) <= D(2)
    assert r.retention.budget_cap_rate == D("0.0240") and r.overrides_count == 0 and len(r.assumptions) == len(REGISTRY)


def test_minimum_price_range(cfg):
    r = deal(cfg)
    low, exp, high = r.minimum_price_usd.low, r.minimum_price_usd.expected, r.minimum_price_usd.high
    assert low < exp < high and exp == D(17000)  # 17,0xx rounded up to the next 100


def test_warnings_explain_the_main_risks(cfg):
    text = " ".join(deal(cfg, price_usd=D(36000)).warnings)  # a high price trips the margin warning
    assert "benchmark, not your agency" in text and "must finance" in text and "Margin above 60%" in text


def test_a_price_below_the_minimum_is_flagged(cfg):
    assert any("below the minimum" in w for w in deal(cfg, price_usd=D(9000)).warnings)


def test_a_stale_exchange_rate_is_flagged(cfg):
    views = build_views(REGISTRY, RAW)
    r = analyze_deal(DealRequest(hours=D(1000)), cfg, views, "2026-10-26", today=date(2026, 12, 6))
    assert any("41 days old" in w for w in r.warnings)
    assert rate_age_days("not a date", date(2026, 12, 6)) is None and rate_age_days(None, date(2026, 12, 6)) is None


def test_stress_inputs_flow_through(cfg):
    base, stressed = deal(cfg), deal(cfg, payroll_growth=D("0.22"), fx_rate=D(50))
    assert stressed.risk.margin_pct < base.risk.margin_pct


def test_client_budget_sets_the_corridor_ceiling(cfg):
    r = deal(cfg, client_budget_usd=D(30000))
    assert r.corridor.ceiling_source == "client budget" and r.corridor.ceiling_usd == D("30000.00")
