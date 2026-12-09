"""The full journey from Section 13: register -> upload -> analysis -> matches -> send -> company analysis ->
offer/decline -> client comparison, plus the isolation checks along the way."""
from sqlalchemy import select

from app.db.models import ConsentRecord, Submission
from tests.market_helpers import PRIVATE_KEYS, all_keys, create_project, setup_market


def test_full_journey(market):
    client, alpha, beta, gamma = setup_market(market)

    # 2-4: upload (pasted text), automatic analysis and matching
    project = create_project(client)
    a = project["analysis"]
    assert a["source"] == "rule_based" and a["data_kind"] == "rule_extracted" and a["confidence"] == "low"
    assert {"react", "python", "payments"} <= set(a["technologies"])
    assert a["requirements"] and all(r["ref"] for r in a["requirements"])
    matches = project["matches"]["matches"]
    assert 1 <= len(matches) <= 3
    names = [m["company_name"] for m in matches]
    assert names[0] == "Alpha Commerce"  # best coverage and history
    assert all(m["breakdown"] and m["reasons"] is not None for m in matches)
    scores = [m["score"] for m in matches]
    assert scores == sorted(scores, reverse=True)

    # 5-6: select only ONE company even when more matched; it gets its own submission
    alpha_id = alpha.me["company_id"]
    r = client.post(f"/api/v1/client/projects/{project['id']}/submissions", json={"company_ids": [alpha_id]})
    assert r.status_code == 201 and len(r.json()) == 1 and r.json()[0]["status"] == "sent"
    sub_id = r.json()[0]["id"]

    # 7: unselected companies cannot see it
    for other in (beta, gamma):
        assert other.get("/api/v1/company/submissions").json() == []
        assert other.get(f"/api/v1/company/submissions/{sub_id}").status_code == 404
        assert other.post(f"/api/v1/company/submissions/{sub_id}/analyze", json={}).status_code == 404
        assert other.get(f"/api/v1/projects/{project['id']}/document").status_code == 404

    # Company sees it; opening marks it viewed
    inbox = alpha.get("/api/v1/company/submissions").json()
    assert [s["id"] for s in inbox] == [sub_id] and inbox[0]["from"] == "Retail Group"
    assert alpha.get(f"/api/v1/company/submissions/{sub_id}").json()["status"] == "viewed"

    # 8-9: analysis with its own history only
    detail = alpha.post(f"/api/v1/company/submissions/{sub_id}/analyze", json={}).json()
    ca = detail["company_analysis"]
    assert detail["status"] == "under_review"
    assert ca["history_count"] == 3
    assert ca["similar_projects"] and all(p["data_kind"] == "historical_actual" for p in ca["similar_projects"])
    assert "Secret analytics platform" not in {p["name"] for p in ca["similar_projects"]}  # Gamma's record
    est = ca["estimate"]
    assert est["method"] == "historical_analogy" and est["hours"]["expected"] > 0
    fin = ca["financials"]
    assert fin["suggested_price_usd"] and fin["break_even_price_usd"]["expected"] < fin["suggested_price_usd"]
    assert len(fin["fx_scenarios"]) == 9 and fin["assumptions_status"] == "unverified"
    assert ca["recommendation"]["level"] in {"GO", "GO_WITH_CONDITIONS", "NO_GO"}
    assert ca["recommendation"]["advisory"] is True
    assert {"code": "unverified_costs"} in ca["recommendation"]["soft"]

    # 10: management submits an offer (human decision)
    r = alpha.post(f"/api/v1/company/submissions/{sub_id}/offer",
                   json={"price": 42000, "currency": "USD", "duration_weeks": 16, "team_size": 4, "message": "Hi"})
    assert r.status_code == 201 and r.json()["status"] == "offer_submitted"
    assert alpha.post(f"/api/v1/company/submissions/{sub_id}/decline", json={}).status_code == 409

    # 11: client compares; never sees internal fields
    cmp_ = client.get(f"/api/v1/client/projects/{project['id']}/offers").json()
    assert len(cmp_["offers"]) == 1 and cmp_["offers"][0]["offer"]["price"] == 42000
    for payload in (cmp_, client.get(f"/api/v1/client/projects/{project['id']}").json(),
                    client.get("/api/v1/client/submissions").json(), client.get("/api/v1/client/dashboard").json()):
        assert not (all_keys(payload) & PRIVATE_KEYS), all_keys(payload) & PRIVATE_KEYS


def test_client_can_send_to_two_and_three_independently(market):
    client, alpha, beta, gamma = setup_market(market)
    project = create_project(client)
    ids = [m["company_id"] for m in project["matches"]["matches"]]
    assert len(ids) >= 2
    r = client.post(f"/api/v1/client/projects/{project['id']}/submissions", json={"company_ids": ids[:2]})
    assert r.status_code == 201
    subs = r.json()
    assert len({s["id"] for s in subs}) == 2 and {s["company_id"] for s in subs} == set(ids[:2])
    # sending again to an already-selected company is refused
    assert client.post(f"/api/v1/client/projects/{project['id']}/submissions",
                       json={"company_ids": ids[:1]}).status_code == 409
    # one company declines, the other's submission is unaffected
    by_company = {s["company_id"]: s["id"] for s in subs}
    first = next(c for c in (alpha, beta, gamma) if c.me["company_id"] == ids[0])
    assert first.post(f"/api/v1/company/submissions/{by_company[ids[0]]}/decline",
                      json={"note": "internal only"}).status_code == 200
    statuses = {s["company_id"]: s["status"] for s in client.get("/api/v1/client/submissions").json()}
    assert statuses[ids[0]] == "declined" and statuses[ids[1]] == "sent"
    assert "internal only" not in client.get(f"/api/v1/client/projects/{project['id']}").text


def test_send_only_to_matched_companies_and_max_three(market):
    client, alpha, *_ = setup_market(market)
    project = create_project(client)
    r = client.post(f"/api/v1/client/projects/{project['id']}/submissions", json={"company_ids": [9999]})
    assert r.status_code == 422 and r.json()["detail"] == "company_not_in_matches"
    r = client.post(f"/api/v1/client/projects/{project['id']}/submissions", json={"company_ids": [1, 2, 3, 4]})
    assert r.status_code == 422
    r = client.post(f"/api/v1/client/projects/{project['id']}/submissions", json={"company_ids": []})
    assert r.status_code == 422


def test_consent_is_recorded(market):
    client, *_ = setup_market(market)
    p = create_project(client, consent=True)
    with market.Session() as db:
        rec = db.scalars(select(ConsentRecord).where(ConsentRecord.subject_id == p["id"])).all()
    assert len(rec) == 1 and rec[0].granted is True and rec[0].processor == "google_gemini"
    # no key configured on the test server -> local analysis, and the UI is told why
    assert p["analysis"]["source"] == "rule_based" and "ai_not_configured" in p["analysis"]["warnings"]


def test_manual_hours_and_test_price(market):
    client, alpha, *_ = setup_market(market)
    project = create_project(client)
    sub = client.post(f"/api/v1/client/projects/{project['id']}/submissions",
                      json={"company_ids": [alpha.me["company_id"]]}).json()[0]
    ca = alpha.post(f"/api/v1/company/submissions/{sub['id']}/analyze",
                    json={"hours_override": 500, "price_usd": 30000}).json()["company_analysis"]
    assert ca["estimate"]["method"] == "manual" and ca["estimate"]["data_kind"] == "manual"
    assert ca["financials"]["evaluated_price_usd"] == 30000
    with market.Session() as db:
        assert db.get(Submission, sub["id"]).status == "under_review"


def test_insufficient_data_when_company_has_no_history(market):
    beta = market.register("company", "solo@example.com", company_name="Solo")
    beta.put("/api/v1/company/profile", json={"name": "Solo", "technologies": ["react", "python", "payments"],
                                              "capabilities": ["web-development", "ecommerce"], "industries": ["retail"]})
    client = market.register("client", "c2@example.com")
    project = create_project(client)
    assert [m["company_id"] for m in project["matches"]["matches"]] == [beta.me["company_id"]]
    assert {"code": "no_shared_history"} in project["matches"]["matches"][0]["gaps"]
    sub = client.post(f"/api/v1/client/projects/{project['id']}/submissions",
                      json={"company_ids": [beta.me["company_id"]]}).json()[0]
    ca = beta.post(f"/api/v1/company/submissions/{sub['id']}/analyze", json={}).json()["company_analysis"]
    assert ca["estimate"] is None and ca["financials"] is None
    assert ca["recommendation"]["level"] == "INSUFFICIENT_DATA"
    assert "insufficient_history" in ca["warnings"] and "no_history" in ca["warnings"]
