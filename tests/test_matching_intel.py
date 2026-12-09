"""Matching formula, historical analogy estimate and recommendation rules (pure functions, no database)."""
from app.db.models import Company, HistoricalProject
from app.services.company_intel import AnalysisRequest, analogy_estimate, analyze_submission, recommend, CostAssumptions
from app.services.matching import WEIGHTS, CompanyEvidence, match_companies, score_company, rfp_tokens
from tests.conftest import golden_config

ANALYSIS = {"summary": "online store with card payments", "requirements": [{"text": "storefront with cart", "ref": "1"}],
            "technologies": ["react", "payments"], "capabilities": ["web-development"], "industry": "retail",
            "complexity": "medium"}


def company(i, techs=(), caps=(), inds=(), avail=True):
    return Company(id=i, name=f"C{i}", technologies=list(techs), capabilities=list(caps), industries=list(inds),
                   available_for_matching=avail, is_demo=False, cost_assumptions={})


def hist(i, cid, name, techs, industry="", complexity=None, actual=None, est=None, dur=None, team=None, public=False):
    return HistoricalProject(id=i, company_id=cid, name=name, description=name, technologies=list(techs),
                             industry=industry, complexity=complexity, actual_hours=actual, estimated_hours=est,
                             duration_weeks=dur, team_size=team, public_reference=public, source="company")


def test_score_formula_by_hand():
    c = company(1, techs=["React"], caps=["web-development"], inds=["retail"])
    ev = CompanyEvidence(c, [])
    r = score_company(ANALYSIS, ev, rfp_tokens(ANALYSIS))
    # technology 1/2, capability 1, history 0, domain 1, complexity 0 (no history)
    expected = 100 * (0.35 * 0.5 + 0.20 * 1 + 0.20 * 0 + 0.15 * 1 + 0.10 * 0) / sum(WEIGHTS.values())
    assert r["score"] == round(expected, 1)
    assert r["breakdown"]["technology"]["missing"] == ["payments"]
    assert {"code": "no_shared_history"} in r["gaps"]


def test_components_not_applicable_are_dropped():
    a = ANALYSIS | {"industry": None, "capabilities": []}
    r = score_company(a, CompanyEvidence(company(1, techs=["react", "payments"]), []), rfp_tokens(a))
    assert set(r["breakdown"]) == {"technology", "history", "complexity"}
    assert r["score"] == round(100 * 0.35 / (0.35 + 0.20 + 0.10), 1)


def test_top3_ordering_threshold_and_explanation():
    evs = [CompanyEvidence(company(i, techs=["react", "payments"], caps=["web-development"], inds=["retail"]),
                           [hist(i, i, "online store with card payments", ["react"], "retail", "high", 500)])
           for i in range(1, 5)]
    evs.append(CompanyEvidence(company(9, techs=["cobol"]), []))  # no overlap: never suitable
    out = match_companies(ANALYSIS, evs)
    assert len(out["matches"]) == 3 and 9 not in {m["company_id"] for m in out["matches"]}
    assert [m["company_id"] for m in out["matches"]] == [1, 2, 3]  # tie broken by id, deterministic
    one = match_companies(ANALYSIS, evs[-2:])
    assert len(one["matches"]) == 1 and one["notes"][0]["code"] == "fewer_than_three"
    assert one["notes"][0]["considered"] == 2 and one["notes"][0]["suitable"] == 1


def test_confidential_experience_hides_names():
    c = company(1, techs=["react", "payments"])
    ev = CompanyEvidence(c, [hist(1, 1, "Top secret online store payments", ["react"], public=False),
                             hist(2, 1, "Public online store payments", ["react"], public=True)])
    r = score_company(ANALYSIS, ev, rfp_tokens(ANALYSIS))
    names = {e["name"] for e in r["relevant_experience"]}
    assert "Top secret online store payments" not in names and "Public online store payments" in names


def test_analogy_estimate_is_similarity_weighted():
    a = hist(1, 1, "a", [], actual=100, dur=4, team=2)
    b = hist(2, 1, "b", [], actual=400, dur=10, team=4)
    est = analogy_estimate([(a, 0.3), (b, 0.1)])
    assert est["hours"] == {"optimistic": 100, "expected": round((100 * 0.3 + 400 * 0.1) / 0.4, 1), "pessimistic": 400}
    assert est["duration_weeks"] == round((4 * 0.3 + 10 * 0.1) / 0.4, 1) and est["team_size"] == round((2 * .3 + 4 * .1) / .4)
    assert est["confidence"] == "medium" and est["data_kind"] == "computed"
    assert analogy_estimate([(hist(3, 1, "c", []), 0.5)]) is None  # no actual hours -> no estimate


def test_recommendation_rules():
    c = company(1, techs=["react", "payments"])
    est = {"confidence": "high"}
    fin_ok = {"fx_scenarios": [{"margin_pct": 0.4}], "target_margin": 0.35}
    verified = CostAssumptions(confirmed=True)
    h = [hist(1, 1, "x", ["react"], complexity="high")]
    assert recommend(est, fin_ok, ANALYSIS, c, h, verified, 1.0)["level"] == "GO"
    assert recommend(est, fin_ok, ANALYSIS, c, h, CostAssumptions(), 1.0)["level"] == "GO_WITH_CONDITIONS"
    loss = {"fx_scenarios": [{"margin_pct": -0.01}], "target_margin": 0.35}
    assert recommend(est, loss, ANALYSIS, c, h, verified, 1.0)["level"] == "NO_GO"
    gap = recommend(est, fin_ok, ANALYSIS | {"technologies": ["react", "a", "b", "c"]}, c, h, verified, 1.0)
    assert gap["level"] == "NO_GO" and gap["hard"][0]["code"] == "tech_gap"
    assert recommend(None, None, ANALYSIS, c, h, verified, None)["level"] == "INSUFFICIENT_DATA"


def test_analysis_uses_only_given_history_and_never_ai_without_consent():
    class Boom:
        def generate_json(self, *a, **k):
            raise AssertionError("LLM must not be called")

    c = company(1, techs=["react", "payments"])
    out = analyze_submission(rfp_text="online store with card payments", analysis=ANALYSIS, company=c,
                             history=[hist(1, 1, "online store payments", ["react"], actual=300, est=250)],
                             base_cfg=golden_config(), llm=Boom(), use_ai=False, req=AnalysisRequest())
    assert out["used_ai"] is False and "ai_not_used" in out["warnings"]
    assert [p["id"] for p in out["similar_projects"]] == [1]
    assert out["overrun_factor"] == 1.2
