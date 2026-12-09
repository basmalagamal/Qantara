"""Server-rendered pages (Jinja2). Each protected page checks the session and role on the server; the JS on the
page then loads data from the JSON API, which enforces the same rules again."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from markupsafe import Markup

from app.core.i18n import LANGS, messages, pick_lang, translator
from app.core.security import DB, user_from_request
from app.db.models import User

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).resolve().parents[1] / "templates")

CLIENT_NAV = [("home", "/client", "house"), ("proposals", "/client/proposals", "file"),
              ("projects", "/client/projects", "folder"), ("profile", "/client/profile", "user")]
COMPANY_NAV = [("dashboard", "/company", "grid"), ("proposals", "/company/proposals", "file"),
               ("offers", "/company/offers", "send"), ("history", "/company/history", "archive"),
               ("analytics", "/company/analytics", "chart"), ("profile", "/company/profile", "building"),
               ("settings", "/company/settings", "gear")]


def _render(request: Request, template: str, user: User | None, page: str, **ctx) -> HTMLResponse:
    lang = pick_lang(request.cookies.get("lang") or (user.locale if user else None),
                     request.headers.get("accept-language"))
    i18n_json = json.dumps(messages(lang), ensure_ascii=False).replace("</", "<\\/")
    nav = CLIENT_NAV if user and user.role == "client" else COMPANY_NAV if user else []
    response = templates.TemplateResponse(request, template, {
        "t": translator(lang), "lang": lang, "dir": LANGS[lang], "user": user, "page": page, "nav": nav,
        "i18n_json": Markup(i18n_json), "company_name": user.company.name if user and user.company else None, **ctx})
    response.headers["Cache-Control"] = "no-store"
    return response


def _guard(request: Request, db, role: str | None):
    user = user_from_request(request, db)
    if user is None:
        return None, RedirectResponse("/login", status_code=303)
    if role and user.role != role:
        return None, RedirectResponse("/client" if user.role == "client" else "/company", status_code=303)
    return user, None


@router.get("/")
def root(request: Request, db: DB):
    user = user_from_request(request, db)
    if user is None:
        return RedirectResponse("/login", status_code=302)
    return RedirectResponse("/client" if user.role == "client" else "/company", status_code=302)


@router.get("/login")
def login_page(request: Request, db: DB):
    return _render(request, "auth/login.html", user_from_request(request, db), "login")


@router.get("/register")
def register_page(request: Request, db: DB):
    return _render(request, "auth/register.html", user_from_request(request, db), "register")


@router.get("/lang/{code}")
def switch_lang(code: str, request: Request):
    back = request.query_params.get("next", "/")
    if not back.startswith("/") or back.startswith("//"):
        back = "/"  # no open redirect
    response = RedirectResponse(back, status_code=303)
    if code in LANGS:
        response.set_cookie("lang", code, samesite="lax", max_age=365 * 86400, path="/")
    return response


@router.get("/help")
def help_page(request: Request, db: DB):
    user, redirect = _guard(request, db, None)
    return redirect or _render(request, "help.html", user, "help")


CLIENT_PAGES = {
    "/client": ("client/home.html", "home"),
    "/client/projects": ("client/projects.html", "projects"),
    "/client/proposals": ("client/proposals.html", "proposals"),
    "/client/profile": ("client/profile.html", "profile"),
}
COMPANY_PAGES = {
    "/company": ("company/dashboard.html", "dashboard"),
    "/company/proposals": ("company/proposals.html", "proposals"),
    "/company/offers": ("company/offers.html", "offers"),
    "/company/history": ("company/history.html", "history"),
    "/company/analytics": ("company/analytics.html", "analytics"),
    "/company/profile": ("company/profile.html", "profile"),
    "/company/settings": ("company/settings.html", "settings"),
}


def _static_page(path: str, template: str, page: str, role: str):
    def view(request: Request, db: DB):
        user, redirect = _guard(request, db, role)
        return redirect or _render(request, template, user, page)

    router.add_api_route(path, view, methods=["GET"], include_in_schema=False, name=f"page:{path}")


for _path, (_tpl, _page) in CLIENT_PAGES.items():
    _static_page(_path, _tpl, _page, "client")
for _path, (_tpl, _page) in COMPANY_PAGES.items():
    _static_page(_path, _tpl, _page, "company")


@router.get("/client/projects/{project_id}")
def client_project_page(project_id: int, request: Request, db: DB):
    user, redirect = _guard(request, db, "client")
    return redirect or _render(request, "client/project.html", user, "projects", item_id=project_id)


@router.get("/client/projects/{project_id}/compare")
def client_compare_page(project_id: int, request: Request, db: DB):
    user, redirect = _guard(request, db, "client")
    return redirect or _render(request, "client/compare.html", user, "proposals", item_id=project_id)


@router.get("/company/proposals/{submission_id}")
def company_proposal_page(submission_id: int, request: Request, db: DB):
    user, redirect = _guard(request, db, "company")
    return redirect or _render(request, "company/proposal.html", user, "proposals", item_id=submission_id)
