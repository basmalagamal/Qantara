"""POST /api/v1/rfps/scope: RFP in, validated scope out. Falls back to a saved scope if the model fails."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException

from app.core.config import PricingConfig, Settings, get_pricing_config, get_settings
from app.schemas.scope import ScopeResult
from app.schemas.scoping import HoursRange, ScopeRequest, ScopeResponse, SimilarProject
from app.schemas.scoping import TermsRequest
from app.services.extraction import TermsOutcome, extract_terms
from app.services.llm import GeminiClient, LLMClient, LLMError
from app.services.projects import PastProject, calibration_factor, load_projects
from app.services.quality import analyze, clean_scope
from app.services.retrieval import RetrieverBundle, make_retriever
from app.services.rfp import RfpNotFound, Segment, load_rfp, segment_rfp
from app.services.scoping import ScopingError, load_cached_scope, scope_rfp

router = APIRouter(prefix="/rfps", tags=["rfps"])


def get_llm(settings: Annotated[Settings, Depends(get_settings)]) -> LLMClient | None:
    if not settings.gemini_api_key:
        return None
    return GeminiClient(settings.gemini_api_key, settings.gemini_model)


@lru_cache
def _cached_bundle(mode: str, data_dir: str, model: str) -> RetrieverBundle:
    """Built once per process: loading the embedding model is slow, so we never do it per request."""
    projects = load_projects(Path(data_dir) / "past_projects.json")
    return make_retriever(mode, projects, Path(data_dir) / "chroma", model)


def get_retriever(settings: Annotated[Settings, Depends(get_settings)]) -> RetrieverBundle:
    return _cached_bundle(settings.retriever, str(settings.data_dir), settings.embedding_model)


def _response(
    scope: ScopeResult,
    source: Literal["gemini", "cache", "cache_fallback"],
    rfp_text: str,
    segments: list[Segment],
    projects: list[PastProject],
    cfg: PricingConfig,
    bundle: RetrieverBundle,
    warnings: list[str],
) -> ScopeResponse:
    factor = calibration_factor(projects)
    raw = scope.total_expected_hours
    calibrated = round(raw * factor, 1)
    low = sum(e.hours_optimistic for e in scope.epics)
    high = sum(e.hours_pessimistic for e in scope.epics)
    similar_pairs = bundle.retriever.search(rfp_text)
    analysis = analyze(
        scope, segments, similar_pairs, bundle.retriever.kind, calibrated,
        cfg.engineers, float(cfg.hours_per_engineer_week),
    )
    gate = float(cfg.confidence_gate)
    return ScopeResponse(
        scope=scope,
        source=source,
        raw_expected_hours=raw,
        calibration_factor=factor,
        calibrated_hours=calibrated,
        calibrated_range=HoursRange(
            optimistic=round(low * factor, 1), expected=calibrated, pessimistic=round(high * factor, 1)
        ),
        needs_senior_review=analysis.adjusted_confidence < gate,
        confidence_gate=gate,
        adjusted_confidence=analysis.adjusted_confidence,
        evidence_strength=analysis.evidence,
        implied_engineers=analysis.implied_engineers,
        assumed_engineers=cfg.engineers,
        citations=analysis.citations,
        coverage=analysis.coverage,
        similar_projects=[
            SimilarProject(id=p.id, title=p.title, estimated_hours=p.estimated_hours,
                           actual_hours=p.actual_hours, similarity=round(s, 3))
            for p, s in similar_pairs
        ],
        warnings=bundle.warnings + warnings + analysis.warnings,
    )


@router.post("/scope")
def scope_endpoint(
    req: ScopeRequest,
    settings: Annotated[Settings, Depends(get_settings)],
    cfg: Annotated[PricingConfig, Depends(get_pricing_config)],
    llm: Annotated[LLMClient | None, Depends(get_llm)],
    bundle: Annotated[RetrieverBundle, Depends(get_retriever)],
) -> ScopeResponse:
    try:
        text = req.text if req.text is not None else load_rfp(req.rfp_id or "", settings.data_dir)
    except RfpNotFound:
        raise HTTPException(status_code=404, detail=f"RFP '{req.rfp_id}' not found")

    projects = load_projects(settings.data_dir / "past_projects.json")
    segments = segment_rfp(text)
    cached, cache_warning = load_cached_scope(req.rfp_id, settings.data_dir / "cache", segments)
    cached_notes: list[str] = [cache_warning] if cache_warning else []
    if cached:
        cached, clean_notes = clean_scope(cached, segments)
        cached_notes += clean_notes

    def respond(scope, source, extra):
        return _response(scope, source, text, segments, projects, cfg, bundle, extra)

    if req.use_cache and cached:
        return respond(cached, "cache", cached_notes)

    if llm is None:
        if cached:
            return respond(cached, "cache_fallback",
                           ["GEMINI_API_KEY is not set, so a saved scope is shown."] + cached_notes)
        detail = "GEMINI_API_KEY is not set and no usable saved scope exists."
        raise HTTPException(status_code=503, detail=" ".join([detail] + cached_notes))

    try:
        outcome = scope_rfp(text, llm, projects, bundle.retriever)
    except (LLMError, ScopingError) as exc:
        if cached:
            return respond(cached, "cache_fallback",
                           [f"Live scoping failed ({exc}). A saved scope is shown."] + cached_notes)
        raise HTTPException(status_code=502, detail=" ".join([str(exc)] + cached_notes))

    extra = [f"Needed {outcome.attempts} attempts to get a valid scope."] if outcome.attempts > 1 else []
    return respond(outcome.scope, "gemini", extra + outcome.notes)


@router.post("/terms")
def terms_endpoint(
    req: TermsRequest,
    settings: Annotated[Settings, Depends(get_settings)],
    llm: Annotated[LLMClient | None, Depends(get_llm)],
) -> TermsOutcome:
    """Find the client's budget, tender type, payment terms and validity. Every result needs a person to confirm it."""
    try:
        text = req.text if req.text is not None else load_rfp(req.rfp_id or "", settings.data_dir)
    except RfpNotFound:
        raise HTTPException(status_code=404, detail=f"RFP '{req.rfp_id}' not found")
    try:
        return extract_terms(text, llm)
    except (LLMError, ValueError):
        outcome = extract_terms(text, None)
        outcome.warnings.append("The model could not be used, so simple rules were used instead.")
        return outcome
