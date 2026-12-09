from decimal import Decimal as D
from pathlib import Path

import pytest

from app.core.config import PricingConfig, load_pricing_config
from app.services.projects import load_projects
from app.services.retrieval import KeywordRetriever, RetrieverBundle

DATA = Path(__file__).resolve().parents[1] / "data"


def golden_config() -> PricingConfig:
    """Fixed numbers for hand-calculated tests. Editing data/config.json can never break these tests."""
    return PricingConfig(
        default_price_usd=D(36000), default_fx=D(55), labour_and_tools_base_egp=D(800000),
        default_payroll_increase=D("0.10"), overhead_pct_of_revenue=D("0.15"), target_margin=D("0.35"),
        retention_pool_share=D("0.30"), engineers=4, duration_months=4,
    )


@pytest.fixture(scope="session")
def cfg():
    return golden_config()


@pytest.fixture(scope="session")
def data_cfg():
    """The real data/config.json, for tests that check the shipped file."""
    return load_pricing_config(DATA / "config.json")


@pytest.fixture
def projects():
    """Fresh objects per test, so one test mutating a project can never leak into another (stable fixture)."""
    return load_projects(DATA / "past_projects.json")


@pytest.fixture
def keyword_bundle(projects):
    return RetrieverBundle(KeywordRetriever(projects))


# ---------------------------------------------------------------- marketplace (DB-backed) fixtures


class Market:
    """A TestClient per user on one fresh SQLite database. Each client keeps its own session cookie."""

    def __init__(self, app, sessionmaker):
        self.app = app
        self.Session = sessionmaker

    def client(self):
        from fastapi.testclient import TestClient

        c = TestClient(self.app)
        c.headers.update({"X-Qantara-CSRF": "1"})
        return c

    def register(self, role, email, **extra):
        c = self.client()
        body = {"email": email, "password": "correct-horse-1", "full_name": "User " + email.split("@")[0], "role": role} | extra
        if role == "company":
            body.setdefault("company_name", email.split("@")[0].title() + " Co")
        r = c.post("/api/v1/auth/register", json=body)
        assert r.status_code == 201, r.text
        c.me = r.json()
        return c


@pytest.fixture
def market(tmp_path):
    from app.api.rfps import get_llm
    from app.core.config import Settings, get_pricing_config, get_settings
    from app.db.models import Base
    from app.db.session import get_db, make_engine
    from app.main import app
    from sqlalchemy.orm import sessionmaker

    engine = make_engine(f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    settings = Settings(upload_dir=tmp_path / "uploads", gemini_api_key=None, retriever="keyword",
                        database_url=f"sqlite:///{tmp_path / 'test.db'}")

    def _db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _db
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_llm] = lambda: None
    app.dependency_overrides[get_pricing_config] = golden_config
    m = Market(app, SessionLocal)
    m.settings = settings
    yield m
    app.dependency_overrides.clear()
    engine.dispose()
