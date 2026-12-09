import pytest
from fastapi.testclient import TestClient

from app.api.rfps import get_llm, get_retriever
from app.core.config import get_pricing_config
from app.main import app
from app.services.llm import LLMError
from app.services.projects import load_projects
from app.services.retrieval import KeywordRetriever, RetrieverBundle
from tests.conftest import DATA, golden_config
from tests.fakes import FakeLLM

client = TestClient(app)
GOOD = (DATA / "cache" / "scope_rfp_1.json").read_text(encoding="utf-8")


@pytest.fixture(autouse=True)
def reset_overrides():
    """Every test uses the keyword retriever, so no model is downloaded."""
    app.dependency_overrides[get_pricing_config] = golden_config
    app.dependency_overrides[get_retriever] = lambda: RetrieverBundle(
        KeywordRetriever(load_projects(DATA / "past_projects.json"))
    )
    yield
    app.dependency_overrides.clear()


def use_llm(llm):
    app.dependency_overrides[get_llm] = lambda: llm


def test_live_scope_from_rfp_id():
    use_llm(FakeLLM([GOOD]))
    r = client.post("/api/v1/rfps/scope", json={"rfp_id": "rfp_1"})
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "gemini" and not any("attempts" in w for w in body["warnings"])
    assert body["calibration_factor"] == 1.22
    assert body["calibrated_hours"] == round(body["raw_expected_hours"] * 1.22, 1)
    assert body["evidence_strength"] == "unknown"  # keyword retriever in tests
    assert body["adjusted_confidence"] == 0.78 and body["needs_senior_review"] is False
    assert body["assumed_engineers"] == 4 and body["implied_engineers"] > 0
    assert body["citations"]["3.2"].startswith("3.2 Shoppers")
    assert body["coverage"]["cited_segments"] > 0
    r = body["calibrated_range"]
    assert r["optimistic"] < r["expected"] < r["pessimistic"] and r["expected"] == body["calibrated_hours"]
    assert any("full-time engineers" in w for w in body["warnings"])  # hours imply fewer than 4 engineers
    assert "P01" in [p["id"] for p in body["similar_projects"]]
    assert body["scope"]["epics"][0]["expected_hours"] > 0


def test_retry_is_reported_as_a_warning():
    use_llm(FakeLLM(["{}", GOOD]))
    body = client.post("/api/v1/rfps/scope", json={"rfp_id": "rfp_1"}).json()
    assert body["source"] == "gemini" and "2 attempts" in body["warnings"][0]


def test_use_cache_skips_the_model():
    llm = FakeLLM([])
    use_llm(llm)
    body = client.post("/api/v1/rfps/scope", json={"rfp_id": "rfp_2", "use_cache": True}).json()
    assert body["source"] == "cache" and llm.prompts == []


def test_no_api_key_falls_back_to_cache():
    use_llm(None)
    body = client.post("/api/v1/rfps/scope", json={"rfp_id": "rfp_1"}).json()
    assert body["source"] == "cache_fallback" and "GEMINI_API_KEY" in body["warnings"][0]


def test_model_failure_falls_back_to_cache():
    use_llm(FakeLLM([LLMError("Gemini request failed (Timeout)")]))
    body = client.post("/api/v1/rfps/scope", json={"rfp_id": "rfp_1"}).json()
    assert body["source"] == "cache_fallback" and "Live scoping failed" in body["warnings"][0]


def test_pasted_text_without_cache_and_failing_model_returns_502():
    use_llm(FakeLLM([LLMError("down")]))
    text = "1. Background\n1.1 We need a small website with a contact form and a blog for our shop."
    r = client.post("/api/v1/rfps/scope", json={"text": text})
    assert r.status_code == 502


def test_pasted_text_without_key_or_cache_returns_503():
    use_llm(None)
    text = "1. Background\n1.1 We need a small website with a contact form and a blog for our shop."
    assert client.post("/api/v1/rfps/scope", json={"text": text}).status_code == 503


def test_unknown_rfp_is_404():
    use_llm(None)
    assert client.post("/api/v1/rfps/scope", json={"rfp_id": "missing"}).status_code == 404


@pytest.mark.parametrize("payload", [{}, {"rfp_id": "rfp_1", "text": "x" * 60}, {"rfp_id": "../x"}, {"text": "short"}])
def test_bad_requests_return_422(payload):
    use_llm(None)
    assert client.post("/api/v1/rfps/scope", json=payload).status_code == 422


def test_retriever_warning_is_passed_to_the_response():
    app.dependency_overrides[get_retriever] = lambda: RetrieverBundle(
        KeywordRetriever(load_projects(DATA / "past_projects.json")), ["Semantic search is unavailable (OSError)."]
    )
    use_llm(FakeLLM([GOOD]))
    body = client.post("/api/v1/rfps/scope", json={"rfp_id": "rfp_1"}).json()
    assert "Semantic search is unavailable" in body["warnings"][0]


def test_real_rfq_saved_scope_is_served_cleaned():
    use_llm(None)
    body = client.post("/api/v1/rfps/scope", json={"rfp_id": "rfp_real_challengegov"}).json()
    assert body["source"] == "cache_fallback"
    assert all(len(e["rfp_clause_refs"]) <= 10 for e in body["scope"]["epics"])
    assert any("heading citation" in w for w in body["warnings"])
