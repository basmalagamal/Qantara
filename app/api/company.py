"""Company portal API. Every query is scoped to the caller's company_id."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.client import LLM, record_consent
from app.api.views import company_profile, history_view, submission_for_company
from app.core.config import PricingConfig, get_pricing_config
from app.core.security import DB, CompanyUser
from app.db.models import Company, HistoricalProject, Offer, Submission, User
from app.services.access import company_history, company_submission, own_history
from app.services.company_intel import AnalysisRequest, CostAssumptions, analyze_submission

router = APIRouter(prefix="/company", tags=["company"])
Config = Annotated[PricingConfig, Depends(get_pricing_config)]
Tag = Annotated[str, Field(min_length=1, max_length=60)]
CLOSED = {"offer_submitted", "declined"}


class ProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str = Field(min_length=2, max_length=160)
    description: str = Field(default="", max_length=4000)
    country: str = Field(default="", max_length=80)
    website: str = Field(default="", max_length=255, pattern=r"^(https?://\S+)?$")
    industries: list[Tag] = Field(default_factory=list, max_length=20)
    technologies: list[Tag] = Field(default_factory=list, max_length=60)
    capabilities: list[Tag] = Field(default_factory=list, max_length=30)
    available_for_matching: bool = True


class HistoryIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    reference: str = Field(default="", max_length=40)
    name: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=4000)
    technologies: list[Tag] = Field(default_factory=list, max_length=40)
    industry: str = Field(default="", max_length=80)
    complexity: Literal["low", "medium", "high"] | None = None
    estimated_hours: float | None = Field(default=None, gt=0, le=1_000_000)
    actual_hours: float | None = Field(default=None, gt=0, le=1_000_000)
    duration_weeks: float | None = Field(default=None, gt=0, le=520)
    team_size: int | None = Field(default=None, ge=1, le=1000)
    outcome: Literal["delivered", "delivered_late", "cancelled"] | None = None
    historical_cost: float | None = Field(default=None, ge=0)
    use_for_matching: bool = True
    public_reference: bool = False


class OfferIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    price: float = Field(gt=0, le=1e9)
    currency: str = Field(default="USD", pattern=r"^[A-Z]{3}$")
    duration_weeks: int = Field(ge=1, le=520)
    team_size: int | None = Field(default=None, ge=1, le=1000)
    valid_until: date | None = None
    message: str = Field(default="", max_length=4000)


class DeclineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = Field(default="", max_length=4000)


def _company(db, user: User) -> Company:
    return db.get(Company, user.company_id)


def _sender(db, s: Submission) -> str:
    owner = db.get(User, s.project.owner_id)
    return (owner.organization or owner.full_name) if owner else ""


@router.get("/profile")
def get_profile(user: CompanyUser, db: DB) -> dict:
    return company_profile(_company(db, user), include_private=True)


@router.put("/profile")
def put_profile(req: ProfileUpdate, user: CompanyUser, db: DB) -> dict:
    c = _company(db, user)
    for k, v in req.model_dump().items():
        setattr(c, k, v)
    db.commit()
    return company_profile(c, include_private=True)


@router.get("/cost-assumptions")
def get_costs(user: CompanyUser, db: DB, cfg: Config) -> dict:
    rc = cfg.rate_card
    return {"values": _company(db, user).cost_assumptions or {},
            "defaults": {"cost_currency": "EGP", "fx_rate": float(cfg.default_fx),
                         "avg_monthly_cost_junior": float(rc.monthly_gross_egp["junior"]),
                         "avg_monthly_cost_mid": float(rc.monthly_gross_egp["mid"]),
                         "avg_monthly_cost_senior": float(rc.monthly_gross_egp["senior"]),
                         "mix_junior": float(rc.team_mix["junior"]), "mix_mid": float(rc.team_mix["mid"]),
                         "mix_senior": float(rc.team_mix["senior"]),
                         "billable_hours_per_month": float(rc.billable_hours_per_month),
                         "overhead_ratio_of_labour": float(cfg.overhead.ratio_of_labour),
                         "tools_and_cloud": float(rc.tools_and_cloud_egp), "target_margin": float(cfg.target_margin),
                         "payroll_increase": float(cfg.default_payroll_increase)},
            "defaults_status": "unverified_placeholder"}


@router.put("/cost-assumptions")
def put_costs(req: CostAssumptions, user: CompanyUser, db: DB) -> dict:
    mix = [req.mix_junior, req.mix_mid, req.mix_senior]
    if any(m is not None for m in mix):
        if any(m is None for m in mix) or abs(sum(mix) - 1) > 0.001:
            raise HTTPException(status_code=422, detail="team_mix_must_sum_to_1")
    c = _company(db, user)
    c.cost_assumptions = {k: (float(v) if isinstance(v, Decimal) else v)
                          for k, v in req.model_dump(exclude_none=True).items()}
    db.commit()
    return {"values": c.cost_assumptions}


@router.get("/history")
def list_history(user: CompanyUser, db: DB) -> list[dict]:
    return [history_view(h) for h in company_history(db, user.company_id)]


@router.post("/history", status_code=201)
def add_history(req: HistoryIn, user: CompanyUser, db: DB) -> dict:
    h = HistoricalProject(company_id=user.company_id, source="company", **req.model_dump())
    db.add(h)
    db.commit()
    return history_view(h)


@router.put("/history/{history_id}")
def update_history(history_id: int, req: HistoryIn, user: CompanyUser, db: DB) -> dict:
    h = own_history(db, user, history_id)
    for k, v in req.model_dump().items():
        setattr(h, k, v)
    db.commit()
    return history_view(h)


@router.delete("/history/{history_id}", status_code=204)
def delete_history(history_id: int, user: CompanyUser, db: DB) -> None:
    db.delete(own_history(db, user, history_id))
    db.commit()


def _subs(db, user: User, status: str | None = None) -> list[Submission]:
    q = select(Submission).where(Submission.company_id == user.company_id)
    if status:
        q = q.where(Submission.status == status)
    return list(db.scalars(q.order_by(Submission.created_at.desc())))


@router.get("/dashboard")
def dashboard(user: CompanyUser, db: DB) -> dict:
    subs = _subs(db, user)
    counts: dict[str, int] = {}
    for s in subs:
        counts[s.status] = counts.get(s.status, 0) + 1
    return {"company": company_profile(_company(db, user), include_private=False), "by_status": counts,
            "new": counts.get("sent", 0), "in_review": counts.get("viewed", 0) + counts.get("under_review", 0),
            "offers_submitted": counts.get("offer_submitted", 0), "declined": counts.get("declined", 0),
            "history_count": len(company_history(db, user.company_id)),
            "recent": [submission_for_company(s, _sender(db, s)) for s in subs[:5]]}


@router.get("/submissions")
def list_submissions(user: CompanyUser, db: DB, status: str | None = None) -> list[dict]:
    return [submission_for_company(s, _sender(db, s)) for s in _subs(db, user, status)]


@router.get("/submissions/{submission_id}")
def get_submission(submission_id: int, user: CompanyUser, db: DB) -> dict:
    s = company_submission(db, user, submission_id)
    if s.status == "sent":
        s.status = "viewed"
        db.commit()
    return submission_for_company(s, _sender(db, s), detail=True)


@router.post("/submissions/{submission_id}/analyze")
def analyze(submission_id: int, req: AnalysisRequest, user: CompanyUser, db: DB, cfg: Config, llm: LLM) -> dict:
    s = company_submission(db, user, submission_id)
    company = _company(db, user)
    if req.ai_consent:
        record_consent(db, user, "submission_analysis", s.id, True)
    use_ai = req.ai_consent and s.project.ai_consent  # both the client and the company agreed
    try:
        result = analyze_submission(rfp_text=s.project.rfp_text, analysis=s.project.analysis or {}, company=company,
                                    history=company_history(db, company.id), base_cfg=cfg, llm=llm,
                                    use_ai=use_ai, req=req)
    except ValueError:  # includes pydantic ValidationError from stored assumptions
        raise HTTPException(status_code=422, detail="invalid_cost_assumptions") from None
    if req.ai_consent and not s.project.ai_consent:
        result["warnings"].append("client_no_ai_consent")
    s.company_analysis = result
    if s.status in {"sent", "viewed"}:
        s.status = "under_review"
    db.commit()
    return submission_for_company(s, _sender(db, s), detail=True)


@router.post("/submissions/{submission_id}/offer", status_code=201)
def submit_offer(submission_id: int, req: OfferIn, user: CompanyUser, db: DB) -> dict:
    s = company_submission(db, user, submission_id)
    if s.status in CLOSED:
        raise HTTPException(status_code=409, detail="already_decided")
    s.offer = Offer(price=req.price, currency=req.currency, duration_weeks=req.duration_weeks,
                    team_size=req.team_size, valid_until=req.valid_until.isoformat() if req.valid_until else None,
                    message=req.message)
    s.status, s.management_decision, s.decided_by = "offer_submitted", "offer", user.id
    db.commit()
    return submission_for_company(s, _sender(db, s), detail=True)


@router.post("/submissions/{submission_id}/decline")
def decline(submission_id: int, req: DeclineIn, user: CompanyUser, db: DB) -> dict:
    s = company_submission(db, user, submission_id)
    if s.status in CLOSED:
        raise HTTPException(status_code=409, detail="already_decided")
    s.status, s.management_decision, s.decided_by, s.decision_note = "declined", "decline", user.id, req.note
    db.commit()
    return submission_for_company(s, _sender(db, s), detail=True)


@router.get("/offers")
def offers(user: CompanyUser, db: DB) -> list[dict]:
    return [submission_for_company(s, _sender(db, s)) for s in _subs(db, user, "offer_submitted")]


@router.get("/analytics")
def analytics(user: CompanyUser, db: DB) -> dict:
    """Counts over this company's own submissions and history. No employee or capacity data."""
    subs = _subs(db, user)
    status: dict[str, int] = {}
    rec: dict[str, int] = {}
    for s in subs:
        status[s.status] = status.get(s.status, 0) + 1
        level = (s.company_analysis or {}).get("recommendation", {}).get("level")
        if level:
            rec[level] = rec.get(level, 0) + 1
    hist = company_history(db, user.company_id)
    tech: dict[str, int] = {}
    for h in hist:
        for t in h.technologies or []:
            tech[t] = tech.get(t, 0) + 1
    by_currency: dict[str, list[float]] = {}
    for s in subs:
        if s.offer:
            by_currency.setdefault(s.offer.currency, []).append(s.offer.price)
    return {"submissions_by_status": status, "recommendations": rec, "history_count": len(hist),
            "history_by_technology": dict(sorted(tech.items(), key=lambda kv: -kv[1])[:10]),
            "offers": {c: {"count": len(v), "total": round(sum(v), 2)} for c, v in by_currency.items()},
            "decided": sum(1 for s in subs if s.status in CLOSED), "received": len(subs)}
