"""Company-side proposal intelligence. Uses ONLY the analysing company's own historical projects and its own
cost assumptions. Output is private to that company (stored on Submission.company_analysis).

Pipeline: similar own projects -> hours / duration / team estimate -> cost and prices (existing costing engine)
-> FX/payroll grid on the scoped cost -> advisory GO / GO_WITH_CONDITIONS / NO_GO / INSUFFICIENT_DATA.
Every figure carries a `data_kind`: historical_actual, ai_generated, computed, manual or assumption.
"""
from __future__ import annotations

import math
import statistics
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.config import OverheadCfg, PricingConfig, RateCard
from app.db.models import Company, HistoricalProject
from app.schemas.costing import HoursQuoteRequest
from app.schemas.quote import QuoteRequest
from app.services.costing import contract_cost, quote_from_hours
from app.services.llm import LLMClient, LLMError
from app.services.matching import LEVEL, rfp_tokens
from app.services.pricing import scenario_grid
from app.services.projects import PastProject, tokens
from app.services.retrieval import KeywordRetriever
from app.services.scoping import ScopingError, scope_rfp
from app.services.taxonomy import normalize_tags

TOP_K = 5
HOURS_PER_WEEK = 40


class CostAssumptions(BaseModel):
    """Company-level cost assumptions. Averages per seniority band, never individual salaries."""

    model_config = ConfigDict(extra="forbid")

    confirmed: bool = False  # the company states these are its verified figures
    cost_currency: str = Field(default="EGP", pattern=r"^[A-Z]{3}$")
    fx_rate: Decimal | None = Field(default=None, gt=0, le=10_000, description="cost currency per 1 USD")
    avg_monthly_cost_junior: Decimal | None = Field(default=None, gt=0)
    avg_monthly_cost_mid: Decimal | None = Field(default=None, gt=0)
    avg_monthly_cost_senior: Decimal | None = Field(default=None, gt=0)
    mix_junior: Decimal | None = Field(default=None, ge=0, le=1)
    mix_mid: Decimal | None = Field(default=None, ge=0, le=1)
    mix_senior: Decimal | None = Field(default=None, ge=0, le=1)
    billable_hours_per_month: Decimal | None = Field(default=None, gt=0, le=744)
    overhead_ratio_of_labour: Decimal | None = Field(default=None, ge=0, le=5)
    tools_and_cloud: Decimal | None = Field(default=None, ge=0)
    target_margin: Decimal | None = Field(default=None, ge=0, lt=1)
    payroll_increase: Decimal | None = Field(default=None, ge=0, le=1)


class AnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ai_consent: bool = False  # company agrees to send the RFP and its own history summaries to Gemini
    hours_override: Decimal | None = Field(default=None, gt=0, le=100_000)  # management's manual estimate
    price_usd: Decimal | None = Field(default=None, gt=0, le=10_000_000)  # a price to test


def company_pricing_config(base: PricingConfig, raw: dict | None) -> tuple[PricingConfig, CostAssumptions, list[str]]:
    """Global placeholder rate card, overridden by whatever the company has entered."""
    ca = CostAssumptions.model_validate(raw or {})
    rc = base.rate_card
    gross = dict(rc.monthly_gross_egp)
    mix = dict(rc.team_mix)
    for level in ("junior", "mid", "senior"):
        v = getattr(ca, f"avg_monthly_cost_{level}")
        if v is not None:
            gross[level] = v
    if any(getattr(ca, f"mix_{lv}") is not None for lv in ("junior", "mid", "senior")):
        mix = {lv: getattr(ca, f"mix_{lv}") or Decimal(0) for lv in ("junior", "mid", "senior")}
    fields_used = [k for k, v in ca.model_dump(exclude={"confirmed", "cost_currency"}).items() if v is not None]
    card = RateCard(**{**rc.model_dump(), "monthly_gross_egp": gross, "team_mix": mix, "confirmed": ca.confirmed,
                       **({"billable_hours_per_month": ca.billable_hours_per_month} if ca.billable_hours_per_month else {}),
                       **({"tools_and_cloud_egp": ca.tools_and_cloud} if ca.tools_and_cloud is not None else {})})
    overhead = OverheadCfg(**{**base.overhead.model_dump(),
                              **({"ratio_of_labour": ca.overhead_ratio_of_labour, "monthly_egp": None}
                                 if ca.overhead_ratio_of_labour is not None else {})})
    cfg = base.model_copy(update={
        "rate_card": card, "overhead": overhead,
        "target_margin": ca.target_margin if ca.target_margin is not None else base.target_margin,
        "default_fx": ca.fx_rate or base.default_fx,
        "default_payroll_increase": ca.payroll_increase if ca.payroll_increase is not None else base.default_payroll_increase,
    })
    return cfg, ca, fields_used


def _history_tokens(h: HistoricalProject) -> set[str]:
    return tokens(" ".join([h.name, h.description or "", " ".join(h.technologies or []), h.industry or ""]))


def similar_history(analysis: dict, rfp_text: str, history: list[HistoricalProject]) -> list[tuple[HistoricalProject, float]]:
    q = rfp_tokens(analysis) | tokens(rfp_text[:20_000])
    out = []
    for h in history:
        d = _history_tokens(h)
        if q and d:
            s = len(q & d) / math.sqrt(len(q) * len(d))
            if s > 0:
                out.append((h, s))
    out.sort(key=lambda x: (-x[1], x[0].id))
    return out[:TOP_K]


def _wavg(pairs: list[tuple[float, float]]) -> float | None:
    total = sum(w for _, w in pairs)
    return sum(v * w for v, w in pairs) / total if pairs and total > 0 else None


def overrun_factor(history: list[HistoricalProject]) -> float | None:
    ratios = [h.actual_hours / h.estimated_hours for h in history if h.actual_hours and h.estimated_hours]
    return round(statistics.median(ratios), 3) if ratios else None


def analogy_estimate(similar: list[tuple[HistoricalProject, float]]) -> dict | None:
    with_hours = [(h, s) for h, s in similar if h.actual_hours]
    if not with_hours:
        return None
    hours = _wavg([(h.actual_hours, s) for h, s in with_hours])
    duration = _wavg([(h.duration_weeks, s) for h, s in with_hours if h.duration_weeks])
    team = _wavg([(h.team_size, s) for h, s in with_hours if h.team_size])
    best = with_hours[0][1]
    n = len(with_hours)
    confidence = "high" if n >= 3 and best >= 0.30 else "medium" if n >= 2 or best >= 0.20 else "low"
    return {
        "method": "historical_analogy",
        "data_kind": "computed",
        "basis": "similarity-weighted average of actual hours of your similar projects; assumes comparable size",
        "hours": {"optimistic": round(min(h.actual_hours for h, _ in with_hours), 1), "expected": round(hours, 1),
                  "pessimistic": round(max(h.actual_hours for h, _ in with_hours), 1)},
        "duration_weeks": round(duration, 1) if duration else None,
        "team_size": round(team) if team else None,
        "confidence": confidence,
        "projects_used": n,
    }


def ai_estimate(rfp_text: str, history: list[HistoricalProject], llm: LLMClient, overrun: float | None) -> dict:
    """Existing Gemini scoping engine, fed only with this company's projects."""
    past = [PastProject(id=f"H{h.id}", split="train", title=h.name, summary=h.description or h.name,
                        tech_tags=list(h.technologies or []), story_points=1,
                        estimated_hours=int(h.estimated_hours or h.actual_hours), actual_hours=int(h.actual_hours),
                        contract_usd=0)  # cost is never sent to the model
            for h in history if h.actual_hours]
    outcome = scope_rfp(rfp_text, llm, past, KeywordRetriever(past))
    scope = outcome.scope
    factor = overrun or 1.0
    low = sum(e.hours_optimistic for e in scope.epics) * factor
    high = sum(e.hours_pessimistic for e in scope.epics) * factor
    expected = scope.total_expected_hours * factor
    weeks = scope.duration_weeks
    return {
        "method": "ai_scope", "data_kind": "ai_generated",
        "basis": "Gemini work breakdown (PERT per epic) x your median historical overrun factor",
        "hours": {"optimistic": round(low, 1), "expected": round(expected, 1), "pessimistic": round(high, 1)},
        "duration_weeks": weeks, "team_size": max(1, math.ceil(expected / (weeks * HOURS_PER_WEEK))),
        "confidence": "high" if scope.confidence >= 0.8 else "medium" if scope.confidence >= 0.6 else "low",
        "calibration_factor": factor,
        "epics": [{"title": e.title, "expected_hours": e.expected_hours, "refs": e.rfp_clause_refs} for e in scope.epics],
        "assumptions": scope.assumptions, "risks": scope.risks,
    }


def _f(x) -> float | None:
    return None if x is None else float(x)


def financials(hours: dict, duration_weeks: float | None, cfg: PricingConfig, ca: CostAssumptions,
               price_usd: Decimal | None) -> dict:
    expected = Decimal(str(hours["expected"]))
    req = HoursQuoteRequest(
        hours=expected, hours_low=Decimal(str(hours["optimistic"])), hours_high=Decimal(str(hours["pessimistic"])),
        duration_weeks=int(math.ceil(duration_weeks)) if duration_weeks else None)
    base = quote_from_hours(req, cfg)
    suggested = base.minimum_price_usd.expected
    price = price_usd or suggested
    quote = quote_from_hours(req.model_copy(update={"price_usd": price}), cfg) if price else base
    q = quote.quote
    cost = contract_cost(expected, cfg)
    fx = cfg.default_fx
    grid = scenario_grid(QuoteRequest(price_usd=price, fx_rate=fx, payroll_increase=cfg.default_payroll_increase),
                         cfg, cost=cost) if price else []
    total_cost = cost.total_with_growth(cfg.default_payroll_increase)
    return {
        "data_kind": "computed",
        "assumptions_status": "verified" if ca.confirmed else "unverified",
        "cost_currency": ca.cost_currency,
        "fx_rate": float(fx), "payroll_increase": float(cfg.default_payroll_increase),
        "target_margin": float(cfg.target_margin),
        "hourly_labour_cost": float(base.blended_hourly_cost_egp),
        "hourly_overhead": float(base.overhead_per_hour_egp),
        "delivery_cost": float(round(total_cost, 2)),
        "delivery_cost_usd": float(round(total_cost / fx, 2)),
        "minimum_price_usd": base.minimum_price_usd.model_dump(mode="json"),
        "break_even_price_usd": base.breakeven_price_usd.model_dump(mode="json"),
        "suggested_price_usd": _f(suggested),
        "evaluated_price_usd": _f(price),
        "expected_profit": float(q.margin_egp) if q else None,
        "expected_margin_pct": float(q.margin_pct) if q else None,
        "break_even_fx": float(round(total_cost / price, 4)) if price else None,
        "fx_scenarios": [c.model_dump(mode="json") for c in grid],
        "warnings": quote.warnings,
    }


def recommend(est: dict | None, fin: dict | None, analysis: dict, company: Company, history: list[HistoricalProject],
              ca: CostAssumptions, overrun: float | None) -> dict:
    """Advisory only. Hard checks -> NO_GO, soft checks -> GO_WITH_CONDITIONS, none -> GO."""
    if est is None:
        return {"level": "INSUFFICIENT_DATA", "advisory": True, "hard": [], "soft": [{"code": "no_estimate"}],
                "rule": "no hours estimate: add similar historical projects, enable AI analysis or enter hours manually"}
    req_t = set(analysis.get("technologies", []))
    own_t = normalize_tags(company.technologies or [], "tech")
    for h in history:
        own_t |= normalize_tags(h.technologies or [], "tech")
    coverage = len(req_t & own_t) / len(req_t) if req_t else None
    hard, soft = [], []
    if coverage is not None and coverage < 0.4:
        hard.append({"code": "tech_gap", "coverage": round(coverage, 2), "missing": sorted(req_t - own_t)})
    elif coverage is not None and coverage < 0.8:
        soft.append({"code": "partial_tech_coverage", "coverage": round(coverage, 2), "missing": sorted(req_t - own_t)})
    if fin and fin["fx_scenarios"]:
        worst = min(c["margin_pct"] for c in fin["fx_scenarios"])
        if worst < 0:
            hard.append({"code": "scenario_loss", "worst_margin_pct": worst})
        elif worst < fin["target_margin"]:
            soft.append({"code": "scenario_below_target", "worst_margin_pct": worst})
    if est["confidence"] == "low":
        soft.append({"code": "low_confidence_estimate"})
    if not ca.confirmed:
        soft.append({"code": "unverified_costs"})
    if overrun and overrun > 1.2:
        soft.append({"code": "history_overruns", "factor": overrun})
    levels = [LEVEL[h.complexity] for h in history if h.complexity in LEVEL]
    need = LEVEL.get(analysis.get("complexity", ""), 0)
    if need and (not levels or max(levels) < need):
        soft.append({"code": "complexity_not_delivered", "required": analysis.get("complexity")})
    level = "NO_GO" if hard else "GO_WITH_CONDITIONS" if soft else "GO"
    return {"level": level, "advisory": True, "hard": hard, "soft": soft, "tech_coverage": coverage,
            "rule": "NO_GO if tech coverage < 40% or any FX/payroll scenario loses money; "
                    "GO_WITH_CONDITIONS if any soft check fails; otherwise GO. Management decides."}


def analyze_submission(*, rfp_text: str, analysis: dict, company: Company, history: list[HistoricalProject],
                       base_cfg: PricingConfig, llm: LLMClient | None, use_ai: bool, req: AnalysisRequest) -> dict:
    cfg, ca, fields_used = company_pricing_config(base_cfg, company.cost_assumptions)
    similar = similar_history(analysis, rfp_text, history)
    overrun = overrun_factor(history)
    warnings: list[str] = []
    analogy = analogy_estimate(similar)
    ai = None
    if use_ai and llm is not None:
        try:
            ai = ai_estimate(rfp_text, history, llm, overrun)
        except (LLMError, ScopingError):
            warnings.append("ai_estimate_failed")
    elif req.ai_consent and llm is None:
        warnings.append("ai_not_configured")
    elif not use_ai:
        warnings.append("ai_not_used")

    primary = ai or analogy
    if req.hours_override:
        h = float(req.hours_override)
        base_dur = primary["duration_weeks"] if primary else None
        primary = {"method": "manual", "data_kind": "manual", "basis": "entered by company management",
                   "hours": {"optimistic": h, "expected": h, "pessimistic": h},
                   "duration_weeks": base_dur, "team_size": primary["team_size"] if primary else None,
                   "confidence": "medium"}
    if primary is None:
        warnings.append("insufficient_history")
    if not history:
        warnings.append("no_history")
    if not ca.confirmed:
        warnings.append("cost_assumptions_unverified")

    fin = financials(primary["hours"], primary.get("duration_weeks"), cfg, ca, req.price_usd) if primary else None
    if primary and not primary.get("team_size") and primary.get("duration_weeks"):
        primary["team_size"] = max(1, math.ceil(primary["hours"]["expected"] / (primary["duration_weeks"] * HOURS_PER_WEEK)))

    risks = list((ai or {}).get("risks", []))
    assumptions = list((ai or {}).get("assumptions", []))
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "similar_projects": [{
            "id": h.id, "name": h.name, "industry": h.industry, "technologies": h.technologies,
            "complexity": h.complexity, "actual_hours": h.actual_hours, "estimated_hours": h.estimated_hours,
            "duration_weeks": h.duration_weeks, "team_size": h.team_size, "outcome": h.outcome,
            "similarity": round(s, 3), "data_kind": "demo_sample" if h.source == "demo" else "historical_actual",
        } for h, s in similar],
        "history_count": len(history),
        "overrun_factor": overrun,
        "estimate": primary,
        "alternatives": [e for e in (analogy, ai) if e and e is not primary],
        "required_technologies": analysis.get("technologies", []),
        "required_capabilities": analysis.get("capabilities", []),
        "complexity": analysis.get("complexity"),
        "risks": risks, "assumptions": assumptions,
        "financials": fin,
        "cost_assumption_fields_set": fields_used,
        "recommendation": recommend(primary, fin, analysis, company, history, ca, overrun),
        "warnings": warnings,
        "used_ai": ai is not None,
    }
