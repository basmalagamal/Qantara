"""Client portal API: projects, RFP upload and analysis, matching, sending, tracking, offer comparison."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.rfps import get_llm
from app.api.views import project_for_client, submission_for_client
from app.core.security import DB, AnyUser, ClientUser, Conf
from app.db.models import ClientProject, Company, ConsentRecord, HistoricalProject, Submission, User
from app.services.access import can_read_document, not_found, own_project
from app.services.documents import DocumentError, parse_document, resolve_stored, store_document
from app.services.llm import LLMClient
from app.services.matching import CompanyEvidence, match_companies
from app.services.rfp_analysis import analyze_rfp

router = APIRouter(tags=["client"])
LLM = Annotated[LLMClient | None, Depends(get_llm)]
CONSENT_NOTICE_VERSION = "2026-12-v1"


class SendRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    company_ids: list[int] = Field(min_length=1, max_length=3)


class ConsentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ai_consent: bool


def record_consent(db: Session, user: User, subject: str, subject_id: int, granted: bool) -> None:
    db.add(ConsentRecord(user_id=user.id, subject=subject, subject_id=subject_id, granted=granted,
                         notice_version=CONSENT_NOTICE_VERSION))


def run_analysis_and_matching(db: Session, project: ClientProject, llm: LLMClient | None) -> None:
    """RFP analysis then matching, in one step, so the client never moves data between screens."""
    analysis = analyze_rfp(project.rfp_text, llm, project.ai_consent)
    project.analysis = analysis.model_dump(mode="json")
    companies = db.scalars(select(Company).where(Company.available_for_matching.is_(True))).all()
    evidence = []
    for c in companies:
        hist = db.scalars(select(HistoricalProject).where(HistoricalProject.company_id == c.id,
                                                          HistoricalProject.use_for_matching.is_(True))).all()
        evidence.append(CompanyEvidence(company=c, history=list(hist)))
    project.matches = match_companies(project.analysis, evidence)
    if project.status == "draft":
        project.status = "analyzed"


@router.get("/client/dashboard")
def dashboard(user: ClientUser, db: DB) -> dict:
    projects = db.scalars(select(ClientProject).where(ClientProject.owner_id == user.id)
                          .order_by(ClientProject.id.desc())).all()
    subs = [s for p in projects for s in p.submissions]
    counts: dict[str, int] = {}
    for s in subs:
        counts[s.status] = counts.get(s.status, 0) + 1
    latest = max(subs, key=lambda s: s.updated_at, default=None)
    return {"projects": len(projects), "submissions": len(subs), "by_status": counts,
            "offers": sum(1 for s in subs if s.offer), "latest_submission": submission_for_client(latest) if latest else None,
            "recent_projects": [{"id": p.id, "title": p.title, "status": p.status} for p in projects[:5]]}


@router.get("/client/projects")
def list_projects(user: ClientUser, db: DB) -> list[dict]:
    rows = db.scalars(select(ClientProject).where(ClientProject.owner_id == user.id).order_by(ClientProject.id.desc()))
    return [{"id": p.id, "title": p.title, "status": p.status, "created_at": p.created_at.isoformat(),
             "submissions": len(p.submissions), "offers": sum(1 for s in p.submissions if s.offer),
             "complexity": (p.analysis or {}).get("complexity")} for p in rows]


@router.post("/client/projects", status_code=201)
async def create_project(
    user: ClientUser, db: DB, settings: Conf, llm: LLM,
    title: Annotated[str, Form(min_length=3, max_length=200)],
    ai_consent: Annotated[bool, Form()] = False,
    text: Annotated[str | None, Form(max_length=60_000)] = None,
    file: Annotated[UploadFile | None, File()] = None,
) -> dict:
    """Upload a PDF/DOCX/TXT or paste text. Analysis and matching run immediately."""
    has_file = file is not None and bool(file.filename)
    if has_file == bool(text and text.strip()):
        raise HTTPException(status_code=422, detail="send_file_or_text")
    stored = doc_name = kind = None
    if has_file:
        max_bytes = settings.max_upload_mb * 1024 * 1024
        data = await file.read(max_bytes + 1)
        try:
            parsed = parse_document(file.filename or "", data, max_bytes)
        except DocumentError as exc:
            raise HTTPException(status_code=422, detail=exc.code) from None
        stored = store_document(settings.upload_dir, parsed.kind, data)
        doc_name, kind, rfp_text = (file.filename or "")[:255], parsed.kind, parsed.text
    else:
        rfp_text = text.strip()
        if len(rfp_text) < 50:
            raise HTTPException(status_code=422, detail="text_too_short")
    project = ClientProject(owner_id=user.id, title=title.strip(), rfp_text=rfp_text, document_name=doc_name,
                            document_path=stored, document_type=kind, ai_consent=ai_consent, status="draft")
    db.add(project)
    db.flush()
    record_consent(db, user, "client_project", project.id, ai_consent)
    run_analysis_and_matching(db, project, llm)
    db.commit()
    return project_for_client(project)


@router.get("/client/projects/{project_id}")
def get_project(project_id: int, user: ClientUser, db: DB) -> dict:
    return project_for_client(own_project(db, user, project_id), with_text=True)


@router.post("/client/projects/{project_id}/analyze")
def reanalyze(project_id: int, req: ConsentRequest, user: ClientUser, db: DB, llm: LLM) -> dict:
    project = own_project(db, user, project_id)
    if project.submissions:
        raise HTTPException(status_code=409, detail="already_sent")
    project.ai_consent = req.ai_consent
    record_consent(db, user, "client_project", project.id, req.ai_consent)
    run_analysis_and_matching(db, project, llm)
    db.commit()
    return project_for_client(project)


@router.post("/client/projects/{project_id}/submissions", status_code=201)
def send(project_id: int, req: SendRequest, user: ClientUser, db: DB) -> list[dict]:
    """One independent submission per selected company. Only companies from this project's matches."""
    project = own_project(db, user, project_id)
    ids = list(dict.fromkeys(req.company_ids))
    matched = {m["company_id"]: m for m in (project.matches or {}).get("matches", [])}
    if not matched:
        raise HTTPException(status_code=409, detail="not_matched")
    if any(i not in matched for i in ids):
        raise HTTPException(status_code=422, detail="company_not_in_matches")
    existing = {s.company_id for s in project.submissions}
    if any(i in existing for i in ids):
        raise HTTPException(status_code=409, detail="already_sent")
    created = []
    for cid in ids:
        sub = Submission(project_id=project.id, company_id=cid, status="sent", match_score=matched[cid]["score"])
        db.add(sub)
        created.append(sub)
    project.status = "sent"
    db.commit()
    for s in created:
        db.refresh(s)
    return [submission_for_client(s) for s in created]


@router.get("/client/submissions")
def my_submissions(user: ClientUser, db: DB) -> list[dict]:
    rows = db.scalars(select(Submission).join(ClientProject).where(ClientProject.owner_id == user.id)
                      .order_by(Submission.updated_at.desc()))
    return [submission_for_client(s) | {"project_title": s.project.title} for s in rows]


@router.get("/client/projects/{project_id}/offers")
def compare_offers(project_id: int, user: ClientUser, db: DB) -> dict:
    project = own_project(db, user, project_id)
    subs = [submission_for_client(s) for s in project.submissions]
    offers = [s for s in subs if s["offer"]]
    return {"project_id": project.id, "title": project.title, "submissions": subs,
            "offers": sorted(offers, key=lambda s: (s["offer"]["currency"], s["offer"]["price"]))}


@router.get("/projects/{project_id}/document")
def download_document(project_id: int, user: AnyUser, db: DB, settings: Conf) -> FileResponse:
    project = db.get(ClientProject, project_id)
    if project is None or not can_read_document(db, user, project) or not project.document_path:
        raise not_found()
    path = resolve_stored(settings.upload_dir, project.document_path)
    if path is None:
        raise not_found()
    media = {"pdf": "application/pdf", "txt": "text/plain; charset=utf-8",
             "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}[project.document_type]
    return FileResponse(path, media_type=media, filename=project.document_name or path.name,
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})
