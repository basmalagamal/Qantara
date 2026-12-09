"""Seed clearly-labelled DEMO data: three demo companies sharing the 12 sample projects in data/past_projects.json,
plus one demo client. Run after `alembic upgrade head`:

    uv run python -m scripts.seed_demo

Rules followed:
- Sample projects go ONLY to companies flagged is_demo=True, each project to exactly one company (source="demo").
- Industry, capabilities and complexity are DERIVED from the sample text/hours with the documented rules below;
  duration, team size and cost are not in the sample data, so they are left empty rather than invented.
- Passwords: QANTARA_DEMO_PASSWORD if set, otherwise a random one printed once.
"""
from __future__ import annotations

import json
import os
import secrets
import sys

from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.models import Company, HistoricalProject, User
from app.db.session import get_sessionmaker
from app.services.taxonomy import find_terms, normalize_tags

GROUPS = {
    "Demo Commerce Studio (sample data)": ["P01", "P02", "P10", "P12"],
    "Demo Logistics Labs (sample data)": ["P05", "P06", "P07"],
    "Demo Data & Booking Works (sample data)": ["P03", "P04", "P08", "P09", "P11"],
}


def complexity_from_hours(hours: float) -> str:
    """Derived rule for sample data only: < 300 h low, < 800 h medium, otherwise high."""
    return "low" if hours < 300 else "medium" if hours < 800 else "high"


def main() -> int:
    settings = get_settings()
    raw = json.loads((settings.data_dir / "past_projects.json").read_text(encoding="utf-8"))["projects"]
    by_id = {p["id"]: p for p in raw}
    password = os.environ.get("QANTARA_DEMO_PASSWORD") or secrets.token_urlsafe(12)
    db = get_sessionmaker()()
    if db.scalar(select(Company.id).where(Company.is_demo.is_(True))):
        print("Demo data already present; nothing to do.")
        return 0
    for idx, (name, ids) in enumerate(GROUPS.items(), start=1):
        projects = [by_id[i] for i in ids]
        text = " ".join(f"{p['title']}. {p['summary']}" for p in projects)
        industries = sorted(find_terms(text, "ind"))
        techs = sorted(set().union(*(normalize_tags(p["tech_tags"]) for p in projects)))
        caps = sorted(find_terms(text + " " + " ".join(techs), "cap"))
        company = Company(name=name, is_demo=True, available_for_matching=True, industries=industries,
                          technologies=techs, capabilities=caps, cost_assumptions={},
                          description="DEMO company built from the sample projects in data/past_projects.json. "
                                      "Not a real business.")
        db.add(company)
        db.flush()
        for p in projects:
            ind = find_terms(f"{p['title']} {p['summary']}", "ind")
            db.add(HistoricalProject(
                company_id=company.id, reference=p["id"], name=p["title"], description=p["summary"],
                technologies=p["tech_tags"], industry=max(ind, key=ind.get) if ind else "",
                complexity=complexity_from_hours(p["actual_hours"]), estimated_hours=p["estimated_hours"],
                actual_hours=p["actual_hours"], outcome=None, use_for_matching=True, public_reference=True,
                source="demo"))
        db.add(User(email=f"demo-company{idx}@qantara.local", full_name=f"{name} manager", role="company",
                    company_id=company.id, password_hash=hash_password(password)))
    db.add(User(email="demo-client@qantara.local", full_name="Demo Client", organization="Demo Client Org",
                role="client", password_hash=hash_password(password)))
    db.commit()
    print("Seeded 3 demo companies and 1 demo client.")
    print("Logins: demo-client@qantara.local, demo-company1..3@qantara.local")
    if not os.environ.get("QANTARA_DEMO_PASSWORD"):
        print(f"Password (shown once): {password}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
