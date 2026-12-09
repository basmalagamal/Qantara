"""Response shapes with explicit field whitelists. Client-facing views never read cost, margin, the company's
private analysis or historical cost: they are built from allowed fields only, not by filtering a full object."""
from __future__ import annotations

from app.db.models import ClientProject, Company, HistoricalProject, Offer, Submission


def iso(dt) -> str | None:
    return dt.isoformat() if dt else None


def offer_public(o: Offer | None) -> dict | None:
    if o is None:
        return None
    return {"price": o.price, "currency": o.currency, "duration_weeks": o.duration_weeks, "team_size": o.team_size,
            "valid_until": o.valid_until, "message": o.message, "submitted_at": iso(o.created_at)}


def submission_for_client(s: Submission) -> dict:
    return {"id": s.id, "project_id": s.project_id, "company_id": s.company_id, "company_name": s.company.name,
            "company_is_demo": s.company.is_demo, "status": s.status, "match_score": s.match_score,
            "sent_at": iso(s.created_at), "updated_at": iso(s.updated_at), "offer": offer_public(s.offer)}


def project_for_client(p: ClientProject, with_text: bool = False) -> dict:
    out = {"id": p.id, "title": p.title, "status": p.status, "document_name": p.document_name,
           "document_type": p.document_type, "has_document": bool(p.document_path), "ai_consent": p.ai_consent,
           "analysis": p.analysis, "matches": p.matches, "created_at": iso(p.created_at),
           "updated_at": iso(p.updated_at), "submissions": [submission_for_client(s) for s in p.submissions]}
    if with_text:
        out["rfp_text"] = p.rfp_text
    return out


def company_profile(c: Company, include_private: bool) -> dict:
    out = {"id": c.id, "name": c.name, "description": c.description, "country": c.country, "website": c.website,
           "industries": c.industries, "technologies": c.technologies, "capabilities": c.capabilities,
           "available_for_matching": c.available_for_matching, "is_demo": c.is_demo}
    if include_private:
        out["cost_assumptions"] = c.cost_assumptions or {}
    return out


def history_view(h: HistoricalProject) -> dict:
    """Company's own record, shown only to that company."""
    return {k: getattr(h, k) for k in (
        "id", "reference", "name", "description", "technologies", "industry", "complexity", "estimated_hours",
        "actual_hours", "duration_weeks", "team_size", "outcome", "historical_cost", "use_for_matching",
        "public_reference", "source")} | {"data_kind": "demo_sample" if h.source == "demo" else "historical_actual"}


def submission_for_company(s: Submission, sender: str, detail: bool = False) -> dict:
    """`sender` is the client's organisation (or name). The client's e-mail is never shown."""
    p = s.project
    out = {"id": s.id, "project_id": p.id, "title": p.title, "from": sender, "status": s.status,
           "match_score": s.match_score, "received_at": iso(s.created_at), "updated_at": iso(s.updated_at),
           "recommendation": (s.company_analysis or {}).get("recommendation", {}).get("level"),
           "management_decision": s.management_decision, "offer": offer_public(s.offer)}
    if detail:
        out |= {"rfp_analysis": p.analysis, "rfp_text": p.rfp_text, "has_document": bool(p.document_path),
                "document_name": p.document_name, "client_ai_consent": p.ai_consent,
                "company_analysis": s.company_analysis, "decision_note": s.decision_note}
    return out
