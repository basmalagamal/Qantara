"""Platform checks: migrations from a clean database, pages served by FastAPI, i18n/RTL, no frontend build step,
secrets hygiene."""
import json
import re
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect

from app.db.models import Base

ROOT = Path(__file__).resolve().parents[1]


def test_migrations_from_clean_database_match_models(tmp_path):
    url = f"sqlite:///{tmp_path / 'clean.db'}"
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url)
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")
    engine = create_engine(url)
    assert {"users", "companies", "client_projects", "submissions", "offers", "historical_projects",
            "consent_records", "auth_sessions"} <= set(inspect(engine).get_table_names())
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []
    command.downgrade(cfg, "base")
    assert set(inspect(engine).get_table_names()) <= {"alembic_version"}


CLIENT_PAGES = ["/client", "/client/projects", "/client/proposals", "/client/profile", "/client/projects/1",
                "/client/projects/1/compare", "/help"]
COMPANY_PAGES = ["/company", "/company/proposals", "/company/proposals/1", "/company/offers", "/company/history",
                 "/company/analytics", "/company/profile", "/company/settings", "/help"]


def test_pages_require_login_and_role(market):
    anon = market.client()
    for path in CLIENT_PAGES + COMPANY_PAGES:
        r = anon.get(path, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/login", path
    client = market.register("client", "pc@example.com")
    company = market.register("company", "pco@example.com")
    for path in CLIENT_PAGES:
        r = client.get(path)
        assert r.status_code == 200 and 'data-role="client"' in r.text, path
    for path in COMPANY_PAGES:
        r = company.get(path)
        assert r.status_code == 200 and 'data-role="company"' in r.text, path
    assert client.get("/company", follow_redirects=False).headers["location"] == "/client"
    assert company.get("/client/projects", follow_redirects=False).headers["location"] == "/company"


def test_public_pages_and_static_assets(market):
    c = market.client()
    for path in ("/login", "/register"):
        assert c.get(path).status_code == 200
    for asset in ("/static/css/app.css", "/static/js/main.js", "/static/js/api.js", "/static/images/logo.svg",
                  "/static/js/pages/company-proposal.js"):
        assert c.get(asset).status_code == 200, asset


def test_arabic_rtl_and_language_switch(market):
    c = market.client()
    r = c.get("/lang/ar?next=/login", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    page = c.get("/login").text
    assert 'dir="rtl"' in page and 'lang="ar"' in page and "تسجيل الدخول" in page
    assert c.get("/lang/en?next=//evil.example", follow_redirects=False).headers["location"] == "/"
    assert 'dir="ltr"' in c.get("/login").text


def test_translation_files_have_the_same_keys_and_templates_use_known_keys():
    en = json.loads((ROOT / "app/i18n/en.json").read_text(encoding="utf-8"))
    ar = json.loads((ROOT / "app/i18n/ar.json").read_text(encoding="utf-8"))
    missing = set(en) - set(ar) - {"lang.en", "lang.ar"}
    assert not missing, missing
    used = set()
    for f in (ROOT / "app/templates").rglob("*.html"):
        used |= set(re.findall(r"t\('([a-z_.]+)'", f.read_text(encoding="utf-8")))
    for f in (ROOT / "app/static/js").rglob("*.js"):
        used |= set(re.findall(r"t\('([a-z_]+\.[a-z_.]+)'", f.read_text(encoding="utf-8")))
    used = {k for k in used if not k.endswith(".")}  # dynamic keys built as prefix + code
    assert not (used - set(en)), used - set(en)


def test_no_frontend_build_step_or_frameworks():
    for name in ("package.json", "webpack.config.js", "vite.config.js", "tsconfig.json"):
        assert not (ROOT / name).exists()
    js = " ".join(p.read_text(encoding="utf-8") for p in (ROOT / "app/static/js").rglob("*.js"))
    assert "from 'react'" not in js and 'from "react"' not in js
    assert not list((ROOT / "app/static").rglob("*.ts")) and not list((ROOT / "app/static").rglob("*.jsx"))
    assert "innerHTML" not in js  # all API data is rendered with textContent


def test_env_example_has_placeholders_only():
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "GEMINI_API_KEY=your-gemini-api-key-here" in text
    assert not re.search(r"AIza[0-9A-Za-z_\-]{20,}", text)
    assert ".env" in (ROOT / ".gitignore").read_text().splitlines()


def test_frontend_has_no_secrets_or_internal_formulas():
    js = " ".join(p.read_text(encoding="utf-8") for p in (ROOT / "app/static/js").rglob("*.js"))
    assert "GEMINI" not in js and "api_key" not in js.lower()
    assert "billable_hours_per_month" not in js  # cost formulas live on the server


@pytest.mark.parametrize("path", ["/health", "/app/"])
def test_legacy_routes_still_served(path, market):
    assert market.client().get(path).status_code == 200
