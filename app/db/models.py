"""Persistent marketplace data. Every company-owned row carries company_id; every client-owned row carries owner_id.
Queries for tenant data go through app/services/access.py so the ownership filter is never forgotten."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Company(Base):
    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")
    country: Mapped[str] = mapped_column(String(80), default="")
    website: Mapped[str] = mapped_column(String(255), default="")
    industries: Mapped[list] = mapped_column(JSON, default=list)
    technologies: Mapped[list] = mapped_column(JSON, default=list)
    capabilities: Mapped[list] = mapped_column(JSON, default=list)
    available_for_matching: Mapped[bool] = mapped_column(Boolean, default=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)  # seeded sample data, labelled in the UI
    # PRIVATE: company-level cost assumptions (see app/services/company_finance.py). Never sent to clients.
    cost_assumptions: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    users: Mapped[list[User]] = relationship(back_populates="company")
    history: Mapped[list[HistoricalProject]] = relationship(back_populates="company", cascade="all, delete-orphan")


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(160))
    organization: Mapped[str] = mapped_column(String(160), default="")  # client's organisation, shown to companies
    role: Mapped[str] = mapped_column(String(20))  # client | company
    company_id: Mapped[int | None] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), nullable=True)
    locale: Mapped[str] = mapped_column(String(5), default="en")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    company: Mapped[Company | None] = relationship(back_populates="users")


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)  # sha256 of the cookie token
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class HistoricalProject(Base):
    """A company's own delivered project. Actual data entered by the company (or demo sample data)."""

    __tablename__ = "historical_projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    reference: Mapped[str] = mapped_column(String(40), default="")
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    technologies: Mapped[list] = mapped_column(JSON, default=list)
    industry: Mapped[str] = mapped_column(String(80), default="")
    complexity: Mapped[str | None] = mapped_column(String(10), nullable=True)  # low | medium | high
    estimated_hours: Mapped[float | None] = mapped_column(Float, nullable=True)
    actual_hours: Mapped[float | None] = mapped_column(Float, nullable=True)
    duration_weeks: Mapped[float | None] = mapped_column(Float, nullable=True)
    team_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(20), nullable=True)  # delivered | delivered_late | cancelled
    historical_cost: Mapped[float | None] = mapped_column(Float, nullable=True)  # PRIVATE
    use_for_matching: Mapped[bool] = mapped_column(Boolean, default=True)  # aggregate signals only
    public_reference: Mapped[bool] = mapped_column(Boolean, default=False)  # name may be shown to clients
    source: Mapped[str] = mapped_column(String(10), default="company")  # company | demo
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    company: Mapped[Company] = relationship(back_populates="history")


class ClientProject(Base):
    __tablename__ = "client_projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    rfp_text: Mapped[str] = mapped_column(Text)
    document_name: Mapped[str | None] = mapped_column(String(255), nullable=True)  # original name, display only
    document_path: Mapped[str | None] = mapped_column(String(255), nullable=True)  # server-generated file name
    document_type: Mapped[str | None] = mapped_column(String(10), nullable=True)
    ai_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft | analyzed | sent
    analysis: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    matches: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    submissions: Mapped[list[Submission]] = relationship(back_populates="project", cascade="all, delete-orphan")


class ConsentRecord(Base):
    __tablename__ = "consent_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    subject: Mapped[str] = mapped_column(String(40))  # client_project | submission_analysis
    subject_id: Mapped[int] = mapped_column(Integer)
    processor: Mapped[str] = mapped_column(String(40), default="google_gemini")
    granted: Mapped[bool] = mapped_column(Boolean)
    notice_version: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Submission(Base):
    """One independent proposal sent to one company."""

    __tablename__ = "submissions"
    __table_args__ = (UniqueConstraint("project_id", "company_id", name="uq_submission_project_company"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("client_projects.id", ondelete="CASCADE"), index=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="sent")  # sent|viewed|under_review|offer_submitted|declined
    match_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    # PRIVATE to the company: estimation, financials and recommendation
    company_analysis: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    management_decision: Mapped[str | None] = mapped_column(String(20), nullable=True)  # offer | decline
    decision_note: Mapped[str] = mapped_column(Text, default="")
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    project: Mapped[ClientProject] = relationship(back_populates="submissions")
    company: Mapped[Company] = relationship()
    offer: Mapped[Offer | None] = relationship(back_populates="submission", uselist=False, cascade="all, delete-orphan")


class Offer(Base):
    """The commercial offer a company intentionally sends. The only company figures a client sees."""

    __tablename__ = "offers"

    id: Mapped[int] = mapped_column(primary_key=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("submissions.id", ondelete="CASCADE"), unique=True)
    price: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    duration_weeks: Mapped[int] = mapped_column(Integer)
    team_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    valid_until: Mapped[str | None] = mapped_column(String(10), nullable=True)  # ISO date
    message: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    submission: Mapped[Submission] = relationship(back_populates="offer")
