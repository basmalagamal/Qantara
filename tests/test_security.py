"""Security boundaries: authentication, roles, CSRF, tenant isolation, private fields, document access."""
import io

import pytest

from tests.market_helpers import PRIVATE_KEYS, all_keys, create_project, setup_market


def _sent(market):
    client, alpha, beta, gamma = setup_market(market)
    project = create_project(client)
    sub = client.post(f"/api/v1/client/projects/{project['id']}/submissions",
                      json={"company_ids": [alpha.me["company_id"]]}).json()[0]
    alpha.post(f"/api/v1/company/submissions/{sub['id']}/analyze", json={})
    return client, alpha, beta, gamma, project, sub


PROTECTED = [("get", "/api/v1/client/projects"), ("get", "/api/v1/client/dashboard"), ("get", "/api/v1/client/submissions"),
             ("get", "/api/v1/company/profile"), ("get", "/api/v1/company/history"), ("get", "/api/v1/company/submissions"),
             ("get", "/api/v1/company/dashboard"), ("get", "/api/v1/company/analytics"), ("get", "/api/v1/auth/me"),
             ("get", "/api/v1/company/cost-assumptions"), ("get", "/api/v1/projects/1/document")]


@pytest.mark.parametrize("method,path", PROTECTED)
def test_api_requires_login(market, method, path):
    assert getattr(market.client(), method)(path).status_code == 401


def test_roles_are_enforced_server_side(market):
    client, alpha, *_ = setup_market(market)
    assert client.get("/api/v1/company/profile").status_code == 403
    assert client.get("/api/v1/company/submissions").status_code == 403
    assert alpha.get("/api/v1/client/projects").status_code == 403
    assert alpha.post("/api/v1/client/projects", data={"title": "x" * 5, "text": "y" * 60}).status_code == 403


def test_csrf_header_required_for_state_changes(market):
    client, alpha, *_ = setup_market(market)
    del client.headers["X-Qantara-CSRF"]
    r = client.post("/api/v1/client/projects", data={"title": "Hello", "text": "x" * 80})
    assert r.status_code == 403 and r.json()["detail"] == "csrf_header_missing"
    anon = market.client()
    del anon.headers["X-Qantara-CSRF"]
    assert anon.post("/api/v1/auth/login", json={"email": "a@b.cd", "password": "x"}).status_code == 403


def test_login_logout_and_bad_password(market):
    market.register("client", "z@example.com")
    c = market.client()
    assert c.post("/api/v1/auth/login", json={"email": "z@example.com", "password": "wrong-password"}).status_code == 401
    assert c.post("/api/v1/auth/login", json={"email": "Z@Example.com", "password": "correct-horse-1"}).status_code == 200
    assert c.get("/api/v1/auth/me").status_code == 200
    c.post("/api/v1/auth/logout")
    assert c.get("/api/v1/auth/me").status_code == 401


def test_registration_validation(market):
    c = market.client()
    assert c.post("/api/v1/auth/register", json={"email": "bad", "password": "correct-horse-1", "full_name": "Ab",
                                                 "role": "client"}).status_code == 422
    assert c.post("/api/v1/auth/register", json={"email": "a@b.co", "password": "short", "full_name": "Ab",
                                                 "role": "client"}).status_code == 422
    assert c.post("/api/v1/auth/register", json={"email": "a@b.co", "password": "correct-horse-1", "full_name": "Ab",
                                                 "role": "company"}).json()["detail"] == "company_name_required"
    assert c.post("/api/v1/auth/register", json={"email": "a@b.co", "password": "correct-horse-1", "full_name": "Ab",
                                                 "role": "admin"}).status_code == 422
    market.register("client", "dup@example.com")
    assert market.client().post("/api/v1/auth/register", json={
        "email": "dup@example.com", "password": "correct-horse-1", "full_name": "Ab", "role": "client"}).status_code == 409


def test_validation_errors_do_not_echo_input(market):
    c = market.client()
    r = c.post("/api/v1/auth/register", json={"email": "bad", "password": "SuperSecret123!", "full_name": "A",
                                              "role": "client"})
    assert r.status_code == 422 and "SuperSecret123!" not in r.text


def test_passwords_are_hashed(market):
    from sqlalchemy import select
    from app.db.models import User
    market.register("client", "h@example.com")
    with market.Session() as db:
        u = db.scalar(select(User).where(User.email == "h@example.com"))
    assert u.password_hash.startswith("pbkdf2_sha256$") and "correct-horse-1" not in u.password_hash


def test_client_isolation(market):
    client, alpha, *_ = setup_market(market)
    other = market.register("client", "other@example.com")
    project = create_project(client)
    pid = project["id"]
    assert other.get(f"/api/v1/client/projects/{pid}").status_code == 404
    assert other.get(f"/api/v1/client/projects/{pid}/offers").status_code == 404
    assert other.post(f"/api/v1/client/projects/{pid}/submissions",
                      json={"company_ids": [alpha.me["company_id"]]}).status_code == 404
    assert other.post(f"/api/v1/client/projects/{pid}/analyze", json={"ai_consent": False}).status_code == 404
    assert other.get("/api/v1/client/projects").json() == []
    assert other.get("/api/v1/client/submissions").json() == []


def test_company_isolation_of_history_costs_and_submissions(market):
    client, alpha, beta, gamma, project, sub = _sent(market)
    alpha_hist = alpha.get("/api/v1/company/history").json()
    hid = alpha_hist[0]["id"]
    # Gamma cannot read, change or delete Alpha's history, nor see Alpha's submission or financials
    assert hid not in {h["id"] for h in gamma.get("/api/v1/company/history").json()}
    assert gamma.put(f"/api/v1/company/history/{hid}", json={"name": "hijack"}).status_code == 404
    assert gamma.delete(f"/api/v1/company/history/{hid}").status_code == 404
    assert gamma.get(f"/api/v1/company/submissions/{sub['id']}").status_code == 404
    assert gamma.post(f"/api/v1/company/submissions/{sub['id']}/offer",
                      json={"price": 1, "duration_weeks": 1}).status_code == 404
    assert gamma.post(f"/api/v1/company/submissions/{sub['id']}/decline", json={}).status_code == 404
    # Gamma's own profile view never contains Alpha's cost data
    alpha.put("/api/v1/company/cost-assumptions", json={"avg_monthly_cost_mid": 77777})
    assert "77777" not in gamma.get("/api/v1/company/cost-assumptions").text
    assert "77777" not in gamma.get("/api/v1/company/profile").text
    for path in ("/api/v1/company/dashboard", "/api/v1/company/analytics", "/api/v1/company/submissions",
                 "/api/v1/company/offers"):
        body = gamma.get(path).text
        assert "123456" not in body and "Bilingual furniture" not in body


def test_matching_never_exposes_private_company_data(market):
    client, *_ = setup_market(market)
    project = create_project(client)
    text = str(project["matches"])
    for secret in ("123456", "22222", "33333", "987654", "historical_cost", "cost_assumptions", "Secret analytics platform"):
        assert secret not in text
    assert not (all_keys(project["matches"]) & PRIVATE_KEYS)
    # confidential history is described without its name
    gamma_match = next(m for m in project["matches"]["matches"] if m["company_name"] == "Gamma Data")
    assert gamma_match["relevant_experience"]
    assert all(e["confidential"] and e["name"] is None for e in gamma_match["relevant_experience"])


def test_history_not_shared_for_matching_is_ignored(market):
    client, alpha, *_ = setup_market(market)
    for h in alpha.get("/api/v1/company/history").json():
        h2 = {k: h[k] for k in ("reference", "name", "description", "technologies", "industry", "complexity",
                                "estimated_hours", "actual_hours", "duration_weeks", "team_size", "outcome",
                                "historical_cost", "public_reference")} | {"use_for_matching": False}
        assert alpha.put(f"/api/v1/company/history/{h['id']}", json=h2).status_code == 200
    project = create_project(client)
    alpha_m = next(m for m in project["matches"]["matches"] if m["company_name"] == "Alpha Commerce")
    assert alpha_m["breakdown"]["history"]["projects_considered"] == 0 and alpha_m["relevant_experience"] == []


def test_company_not_available_for_matching_is_excluded(market):
    client, alpha, *_ = setup_market(market)
    profile = alpha.get("/api/v1/company/profile").json()
    body = {k: profile[k] for k in ("name", "description", "country", "website", "industries", "technologies",
                                    "capabilities")} | {"available_for_matching": False}
    assert alpha.put("/api/v1/company/profile", json=body).status_code == 200
    project = create_project(client)
    assert "Alpha Commerce" not in {m["company_name"] for m in project["matches"]["matches"]}


def test_document_access(market):
    client, alpha, beta, *_ = setup_market(market)
    data = ("1. Scope\n" + "The system shall provide an online store with card payments and React frontend. " * 3).encode()
    r = client.post("/api/v1/client/projects", data={"title": "Doc project", "ai_consent": "false"},
                    files={"file": ("rfp.txt", io.BytesIO(data), "text/plain")})
    assert r.status_code == 201
    pid = r.json()["id"]
    assert client.get(f"/api/v1/projects/{pid}/document").content == data
    # a company only after the project was sent to it
    assert alpha.get(f"/api/v1/projects/{pid}/document").status_code == 404
    other_client = market.register("client", "o2@example.com")
    assert other_client.get(f"/api/v1/projects/{pid}/document").status_code == 404
    ids = [m["company_id"] for m in r.json()["matches"]["matches"]]
    assert alpha.me["company_id"] in ids
    client.post(f"/api/v1/client/projects/{pid}/submissions", json={"company_ids": [alpha.me["company_id"]]})
    assert alpha.get(f"/api/v1/projects/{pid}/document").status_code == 200
    assert beta.get(f"/api/v1/projects/{pid}/document").status_code == 404
    # stored name is random, never the client's file name
    stored = list(market.settings.upload_dir.iterdir())
    assert len(stored) == 1 and stored[0].name != "rfp.txt" and stored[0].suffix == ".txt"


def test_expired_session_is_rejected(market):
    from datetime import datetime, timedelta, timezone
    from app.db.models import AuthSession
    c = market.register("client", "exp@example.com")
    with market.Session() as db:
        for s in db.query(AuthSession).all():
            s.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    assert c.get("/api/v1/auth/me").status_code == 401


def test_security_headers(market):
    r = market.client().get("/login")
    assert r.headers["X-Frame-Options"] == "DENY" and "script-src 'self'" in r.headers["Content-Security-Policy"]
