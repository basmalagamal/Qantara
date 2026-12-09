"""Explainable company matching. Deterministic formula over data companies made available for matching.

score = 100 x sum(w_i x s_i) / sum(w_i)   over the components that apply to this RFP

| component   | w    | s_i (0..1)                                                                   | applies when            |
|-------------|------|------------------------------------------------------------------------------|-------------------------|
| technology  | 0.35 | share of the RFP's technologies the company lists (profile or shared history) | RFP names technologies |
| capability  | 0.20 | share of the RFP's capabilities in the company profile                       | RFP names capabilities  |
| history     | 0.20 | best word-overlap cosine between the RFP and one shared historical project,   | always                  |
|             |      | divided by HISTORY_FULL (0.30) and capped at 1                                |                         |
| domain      | 0.15 | 1 if the RFP's industry is in the company's industries or shared history     | RFP industry known      |
| complexity  | 0.10 | 1 if a shared project reached the RFP's complexity, 0.5 if one level below    | always                  |

A company is suitable only with score >= MIN_SCORE and at least one technology or capability in common.
Inputs never include costs, margins or historical cost: those fields are not read here at all.
Weights and thresholds are product parameters (documented in docs/TRACEABILITY.md), not learned values.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.db.models import Company, HistoricalProject
from app.services.projects import tokens
from app.services.taxonomy import normalize_tags

WEIGHTS = {"technology": 0.35, "capability": 0.20, "history": 0.20, "domain": 0.15, "complexity": 0.10}
HISTORY_FULL = 0.30
MIN_SCORE = 25.0
TOP_N = 3
LEVEL = {"low": 1, "medium": 2, "high": 3}
FORMULA_VERSION = "match-v1"


@dataclass
class CompanyEvidence:
    company: Company
    history: list[HistoricalProject]  # only rows with use_for_matching=True


def _cosine(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / (len(a) ** 0.5 * len(b) ** 0.5)


def _history_doc(h: HistoricalProject) -> set[str]:
    return tokens(" ".join([h.name, h.description or "", " ".join(h.technologies or []), h.industry or ""]))


def rfp_tokens(analysis: dict) -> set[str]:
    parts = [analysis.get("summary", "")] + [r["text"] for r in analysis.get("requirements", [])]
    parts += analysis.get("technologies", []) + analysis.get("capabilities", [])
    return tokens(" ".join(parts))


def score_company(analysis: dict, ev: CompanyEvidence, rtoks: set[str]) -> dict:
    c = ev.company
    req_t = set(analysis.get("technologies", []))
    req_c = set(analysis.get("capabilities", []))
    industry = analysis.get("industry")
    level = LEVEL.get(analysis.get("complexity", ""), 0)

    comp_t = normalize_tags(c.technologies or [], "tech")
    for h in ev.history:
        comp_t |= normalize_tags(h.technologies or [], "tech")
    comp_c = normalize_tags(c.capabilities or [], "cap")
    comp_i = normalize_tags((c.industries or []) + [h.industry for h in ev.history if h.industry], "ind")

    components: dict[str, dict] = {}
    if req_t:
        hit = sorted(req_t & comp_t)
        components["technology"] = {"score": len(hit) / len(req_t), "matched": hit, "missing": sorted(req_t - comp_t)}
    if req_c:
        hit = sorted(req_c & comp_c)
        components["capability"] = {"score": len(hit) / len(req_c), "matched": hit, "missing": sorted(req_c - comp_c)}
    sims = sorted(((_cosine(rtoks, _history_doc(h)), h) for h in ev.history), key=lambda x: (-x[0], x[1].id))
    best = sims[0][0] if sims else 0.0
    components["history"] = {"score": min(1.0, best / HISTORY_FULL), "best_similarity": round(best, 3),
                             "projects_considered": len(ev.history)}
    if industry:
        components["domain"] = {"score": 1.0 if industry in comp_i else 0.0, "industry": industry}
    levels = [LEVEL[h.complexity] for h in ev.history if h.complexity in LEVEL]
    top = max(levels) if levels else 0
    cx = 1.0 if levels and top >= level else 0.5 if levels and top == level - 1 else 0.0
    components["complexity"] = {"score": cx, "required": analysis.get("complexity"),
                                "highest_delivered": next((k for k, v in LEVEL.items() if v == top), None)}

    total_w = sum(WEIGHTS[k] for k in components)
    score = round(100 * sum(WEIGHTS[k] * v["score"] for k, v in components.items()) / total_w, 1)
    for k, v in components.items():
        v["weight"] = WEIGHTS[k]
        v["score"] = round(v["score"], 3)

    reasons: list[dict] = []
    gaps: list[dict] = []
    if "technology" in components:
        t = components["technology"]
        if t["matched"]:
            reasons.append({"code": "tech_coverage", "matched": t["matched"], "of": len(req_t)})
        if t["missing"]:
            gaps.append({"code": "tech_missing", "items": t["missing"]})
    if "capability" in components:
        cp = components["capability"]
        if cp["matched"]:
            reasons.append({"code": "capability_coverage", "matched": cp["matched"], "of": len(req_c)})
        if cp["missing"]:
            gaps.append({"code": "capability_missing", "items": cp["missing"]})
    if "domain" in components:
        (reasons if components["domain"]["score"] else gaps).append(
            {"code": "domain_match" if components["domain"]["score"] else "domain_no_record", "industry": industry})
    if not ev.history:
        gaps.append({"code": "no_shared_history"})
    elif best > 0:
        reasons.append({"code": "similar_history", "count": sum(1 for s, _ in sims if s > 0)})
    if levels and cx == 1.0 and level:
        reasons.append({"code": "complexity_delivered", "level": components["complexity"]["highest_delivered"]})
    elif level and cx < 1.0:
        gaps.append({"code": "complexity_not_shown", "required": analysis.get("complexity")})

    experience = []
    for s, h in sims[:3]:
        if s <= 0:
            continue
        experience.append({
            "name": h.name if h.public_reference else None,  # confidential unless the company allowed it
            "confidential": not h.public_reference,
            "industry": h.industry or None,
            "technologies": sorted(normalize_tags(h.technologies or [], "tech")),
            "outcome": h.outcome,
            "similarity": round(s, 3),
            "data_kind": "demo_sample" if h.source == "demo" else "historical_actual",
        })

    overlap = bool(components.get("technology", {}).get("matched") or components.get("capability", {}).get("matched"))
    return {
        "company_id": c.id, "company_name": c.name, "is_demo": c.is_demo, "score": score,
        "breakdown": components, "reasons": reasons, "gaps": gaps, "relevant_experience": experience,
        "suitable": score >= MIN_SCORE and overlap,
    }


def match_companies(analysis: dict, evidence: list[CompanyEvidence]) -> dict:
    rtoks = rfp_tokens(analysis)
    scored = [score_company(analysis, ev, rtoks) for ev in evidence]
    suitable = sorted((s for s in scored if s["suitable"]), key=lambda s: (-s["score"], s["company_id"]))
    top = suitable[:TOP_N]
    notes: list[dict] = []
    if len(top) < TOP_N:
        notes.append({"code": "fewer_than_three", "considered": len(scored), "suitable": len(suitable),
                      "min_score": MIN_SCORE})
    if not analysis.get("technologies") and not analysis.get("capabilities"):
        notes.append({"code": "rfp_has_no_tags"})
    return {"formula": FORMULA_VERSION, "weights": WEIGHTS, "min_score": MIN_SCORE, "history_full": HISTORY_FULL,
            "matches": top, "notes": notes, "data_kind": "computed"}
