"""Registration, login, logout, current user. Clients and companies register separately; a company
registration creates the company workspace and its first (management) user."""
from __future__ import annotations

import re
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select

from app.core.security import (
    COOKIE, DB, AnyUser, Conf, check_csrf, create_session, end_session, hash_password, set_session_cookie,
    verify_password,
)
from app.db.models import Company, User

router = APIRouter(prefix="/auth", tags=["auth"])
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,24}$")


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    email: str = Field(max_length=255)
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(min_length=2, max_length=160)
    role: Literal["client", "company"]
    organization: str = Field(default="", max_length=160)
    company_name: str | None = Field(default=None, min_length=2, max_length=160)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        if not EMAIL.match(v):
            raise ValueError("invalid_email")
        return v.lower()


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(max_length=255)
    password: str = Field(max_length=128)


class LocaleRequest(BaseModel):
    locale: Literal["en", "ar"]


def me_view(u: User) -> dict:
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role, "organization": u.organization,
            "company_id": u.company_id, "company_name": u.company.name if u.company else None, "locale": u.locale}


@router.post("/register", status_code=201)
def register(req: RegisterRequest, request: Request, response: Response, db: DB, settings: Conf) -> dict:
    check_csrf(request)
    if db.scalar(select(User.id).where(User.email == req.email)) is not None:
        raise HTTPException(status_code=409, detail="email_taken")
    company = None
    if req.role == "company":
        if not req.company_name:
            raise HTTPException(status_code=422, detail="company_name_required")
        company = Company(name=req.company_name, industries=[], technologies=[], capabilities=[], cost_assumptions={})
        db.add(company)
        db.flush()
    user = User(email=req.email, password_hash=hash_password(req.password), full_name=req.full_name, role=req.role,
                organization=req.organization if req.role == "client" else "",
                company_id=company.id if company else None)
    db.add(user)
    db.commit()
    set_session_cookie(response, create_session(db, user, settings), settings)
    return me_view(user)


@router.post("/login")
def login(req: LoginRequest, request: Request, response: Response, db: DB, settings: Conf) -> dict:
    check_csrf(request)
    user = db.scalar(select(User).where(User.email == req.email.strip().lower()))
    if user is None or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=401, detail="invalid_credentials")
    set_session_cookie(response, create_session(db, user, settings), settings)
    return me_view(user)


@router.post("/logout")
def logout(request: Request, response: Response, db: DB) -> dict:
    check_csrf(request)
    end_session(db, request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(user: AnyUser) -> dict:
    return me_view(user)


@router.put("/locale")
def set_locale(req: LocaleRequest, user: AnyUser, db: DB, response: Response) -> dict:
    user.locale = req.locale
    db.commit()
    response.set_cookie("lang", req.locale, samesite="lax", max_age=365 * 86400, path="/")
    return {"locale": req.locale}
