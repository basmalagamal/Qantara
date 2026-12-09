"""Client-side RFP analysis: Gemini path (fake model), validation, consent gating and rule-based fallback."""
import json

from app.services.llm import LLMError
from app.services.rfp_analysis import analyze_rfp, rule_based_analysis
from tests.fakes import FakeLLM
from tests.market_helpers import RFP

GOOD = json.dumps({
    "summary": "A bilingual online store for a retail chain.",
    "requirements": [{"text": "Storefront with search and cart", "ref": "2.1"},
                     {"text": "Card payments with refunds", "ref": "[2.2]"},
                     {"text": "Sales dashboard with CSV export", "ref": "2.4"}],
    "deliverables": ["Source code", "Training"], "technologies": ["ReactJS", "Python", "Stripe"],
    "capabilities": ["web app", "dashboards-reporting"], "industry": "Retail", "complexity": "medium",
    "complexity_reason": "Several integrations."})
BAD_REF = json.dumps(json.loads(GOOD) | {"requirements": [{"text": "Invented thing", "ref": "9.9"}]})


def test_gemini_path_with_consent_normalises_and_labels():
    llm = FakeLLM([GOOD])
    a = analyze_rfp(RFP, llm, consent=True)
    assert a.source == "gemini" and a.data_kind == "ai_generated"
    assert a.technologies == ["payments", "python", "react"]  # aliases merged
    assert "web-development" in a.capabilities and a.industry == "retail"
    assert [r.ref for r in a.requirements] == ["2.1", "2.2", "2.4"]
    assert "2.2" in llm.prompts[0]


def test_no_consent_means_no_external_call():
    llm = FakeLLM([])  # would raise IndexError if called
    a = analyze_rfp(RFP, llm, consent=False)
    assert a.source == "rule_based" and "ai_no_consent" in a.warnings and llm.prompts == []


def test_invented_citations_are_rejected_then_fallback():
    llm = FakeLLM([BAD_REF, BAD_REF])
    a = analyze_rfp(RFP, llm, consent=True)
    assert a.source == "rule_based" and "ai_failed_fallback" in a.warnings and len(llm.prompts) == 2
    assert "rejected" in llm.prompts[1]


def test_retry_succeeds_after_one_bad_answer():
    a = analyze_rfp(RFP, FakeLLM([BAD_REF, GOOD]), consent=True)
    assert a.source == "gemini"


def test_model_failure_falls_back():
    a = analyze_rfp(RFP, FakeLLM([LLMError("quota")]), consent=True)
    assert a.source == "rule_based" and "ai_failed_fallback" in a.warnings


def test_rule_based_is_extractive():
    a = rule_based_analysis(RFP)
    for r in a.requirements:
        assert r.text.rstrip("…")[:40] in " ".join(RFP.split())  # copied from the RFP, never invented
    assert a.confidence == "low" and a.complexity in {"low", "medium", "high"}
    assert any("documentation" in d for d in a.deliverables)
    assert "maintenance-support" not in a.capabilities  # 'support card payments' is not a support contract


def test_arabic_rfp_is_handled():
    text = "1. المتطلبات\nيجب أن يوفر النظام متجرًا إلكترونيًا باللغة العربية مع الدفع بالبطاقات وتطبيق جوال للعملاء.\n"
    a = rule_based_analysis(text * 2)
    assert a.requirements and "arabic-rtl" in a.technologies
