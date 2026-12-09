"""Tenant-scoped lookups. Every read of tenant data goes through here so the ownership filter is never forgotten.
A row that exists but belongs to someone else is reported as 404, so ids cannot be probed."""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import ClientProject, HistoricalProject, Submission, User


def not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="not_found")


def own_project(db: Session, user: User, project_id: int) -> ClientProject:
    p = db.scalar(select(ClientProject).where(ClientProject.id == project_id, ClientProject.owner_id == user.id))
    if p is None:
        raise not_found()
    return p


def company_submission(db: Session, user: User, submission_id: int) -> Submission:
    s = db.scalar(select(Submission).where(Submission.id == submission_id, Submission.company_id == user.company_id))
    if s is None:
        raise not_found()
    return s


def own_history(db: Session, user: User, history_id: int) -> HistoricalProject:
    h = db.scalar(select(HistoricalProject).where(HistoricalProject.id == history_id,
                                                  HistoricalProject.company_id == user.company_id))
    if h is None:
        raise not_found()
    return h


def company_history(db: Session, company_id: int) -> list[HistoricalProject]:
    return list(db.scalars(select(HistoricalProject).where(HistoricalProject.company_id == company_id)
                           .order_by(HistoricalProject.id)))


def can_read_document(db: Session, user: User, project: ClientProject) -> bool:
    """The owning client, or a company that was explicitly sent this project."""
    if user.role == "client":
        return project.owner_id == user.id
    if user.role == "company" and user.company_id is not None:
        return db.scalar(select(Submission.id).where(Submission.project_id == project.id,
                                                     Submission.company_id == user.company_id)) is not None
    return False
