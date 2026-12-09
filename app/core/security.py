"""Passwords, sessions, roles and CSRF. Standard library crypto only (PBKDF2-SHA256, secrets, hmac).

Sessions: a random token in an HttpOnly, SameSite=Lax cookie; only its SHA-256 is stored in the database.
CSRF: every state-changing API call must carry the X-Qantara-CSRF header. Browsers cannot add a custom
header to a cross-site request without a CORS preflight, and this app enables no CORS, so a forged form
or image request from another site is rejected.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.models import AuthSession, User
from app.db.session import get_db

COOKIE = "qantara_session"
CSRF_HEADER = "X-Qantara-CSRF"
PBKDF2_ROUNDS = 390_000
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ROUNDS)
    return f"pbkdf2_sha256${PBKDF2_ROUNDS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, rounds, salt_hex, digest_hex = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(rounds))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(digest.hex(), digest_hex)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def create_session(db: Session, user: User, settings: Settings) -> str:
    token = secrets.token_urlsafe(32)
    db.add(AuthSession(token_hash=_token_hash(token), user_id=user.id,
                       expires_at=datetime.now(timezone.utc) + timedelta(hours=settings.session_hours)))
    db.commit()
    return token


def end_session(db: Session, token: str | None) -> None:
    if token:
        row = db.scalar(select(AuthSession).where(AuthSession.token_hash == _token_hash(token)))
        if row:
            db.delete(row)
            db.commit()


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)  # SQLite drops the timezone


def user_from_request(request: Request, db: Session) -> User | None:
    token = request.cookies.get(COOKIE)
    if not token or len(token) > 128:
        return None
    row = db.scalar(select(AuthSession).where(AuthSession.token_hash == _token_hash(token)))
    if row is None:
        return None
    if _aware(row.expires_at) < datetime.now(timezone.utc):
        db.delete(row)
        db.commit()
        return None
    return db.get(User, row.user_id)


def check_csrf(request: Request) -> None:
    if request.method not in SAFE_METHODS and request.headers.get(CSRF_HEADER) != "1":
        raise HTTPException(status_code=403, detail="csrf_header_missing")


def current_user(request: Request, db: Annotated[Session, Depends(get_db)]) -> User:
    user = user_from_request(request, db)
    if user is None:
        raise HTTPException(status_code=401, detail="not_authenticated")
    check_csrf(request)
    return user


def require_client(user: Annotated[User, Depends(current_user)]) -> User:
    if user.role != "client":
        raise HTTPException(status_code=403, detail="client_role_required")
    return user


def require_company(user: Annotated[User, Depends(current_user)]) -> User:
    if user.role != "company" or user.company_id is None:
        raise HTTPException(status_code=403, detail="company_role_required")
    return user


def set_session_cookie(response, token: str, settings: Settings) -> None:
    response.set_cookie(COOKIE, token, httponly=True, samesite="lax", secure=settings.cookie_secure,
                        max_age=settings.session_hours * 3600, path="/")


ClientUser = Annotated[User, Depends(require_client)]
CompanyUser = Annotated[User, Depends(require_company)]
AnyUser = Annotated[User, Depends(current_user)]
DB = Annotated[Session, Depends(get_db)]
Conf = Annotated[Settings, Depends(get_settings)]
