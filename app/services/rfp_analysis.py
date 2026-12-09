"""Client-side RFP analysis: summary, requirements, deliverables, technologies, capabilities, complexity, scope size.

Two engines behind one output shape:
- gemini: used only when an API key exists AND the client gave explicit consent to external AI processing.
  The model's answer is validated: requirement citations must be real segment ids, tags are normalised.
- rule_based: deterministic, local, no external calls. Extractive (it only copies sentences from the RFP and
  matches a fixed vocabulary), so it never invents content. Confidence is always reported as low.
Hours are NOT estimated here: hours depend on the delivering company's own history (see company_intel.py).
"""
from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from app.services.llm import LLMClient, LLMError
from app.services.rfp import Segment, render_segments, resolve_ref, segment_rfp
from app.services.taxonomy import find_terms, normalize_tags

Complexity = Literal["low", "medium", "high"]
REQ_WORDS = re.compile(
    r"\b(shall|must|should|will need|needs to|need to|required|requires|is expected to|has to|support|allow|provide)\b"
    r"|يجب|ينبغي|مطلوب", re.IGNORECASE)
DELIVERABLE_WORDS = re.compile(
    r"\b(deliverables?|deliver|handover|hand over|documentation|training|source code|go-live|launch|"
    r"warranty|user manual|test report)\b|تسليم|توثيق|تدريب", re.IGNORECASE)
ADMIN_WORDS = re.compile(r"\b(proposal submission|submit (your|the) proposal|invoice|evaluation criteria|"
                         r"deadline for|questions must|terms and conditions)\b", re.IGNORECASE)
SENTENCE = re.compile(r"(?<=[.!?؟])\s+")


class Requirement(BaseModel):
    text: str = Field(min_length=3, max_length=400)
    ref: str = Field(description="RFP segment id this requirement comes from")


class LlmAnalysis(BaseModel):
    """What the model must return."""

    summary: str = Field(min_length=10, max_length=1500)
    requirements: list[Requirement] = Field(min_length=1, max_length=40)
    deliverables: list[str] = Field(default_factory=list, max_length=20)
    technologies: list[str] = Field(default_factory=list, max_length=30)
    capabilities: list[str] = Field(default_factory=list, max_length=20)
    industry: str | None = None
    complexity: Complexity
    complexity_reason: str = Field(default="", max_length=400)


class ScopeSize(BaseModel):
    size: Literal["small", "medium", "large"]
    requirement_count: int
    deliverable_count: int
    basis: str


class RfpAnalysis(BaseModel):
    summary: str
    requirements: list[Requirement]
    deliverables: list[str]
    technologies: list[str]
    capabilities: list[str]
    industry: str | None
    complexity: Complexity
    complexity_reason: str
    estimated_scope: ScopeSize
    source: Literal["gemini", "rule_based"]
    data_kind: Literal["ai_generated", "rule_extracted"]
    confidence: Literal["low", "medium", "high"]
    warnings: list[str] = Field(default_factory=list)  # stable codes, translated by the UI


SYSTEM = """You analyse a client's software RFP for a B2B marketplace.
Rules:
1. Use ONLY what the RFP says. Never invent requirements, technologies or deliverables.
2. Each requirement cites the id of the RFP segment it comes from (the label in square brackets, e.g. 3.2 or S5).
3. Ignore administrative text (how to submit, invoicing, evaluation, legal terms).
4. technologies: concrete technologies or platforms named or clearly required. capabilities: kinds of work needed
   (for example web-development, mobile-development, systems-integration, dashboards-reporting, ui-ux-design).
5. complexity is low, medium or high, with a one-sentence reason.
6. Return JSON only, matching the schema."""


def _scope_size(n_req: int, n_del: int) -> ScopeSize:
    size = "small" if n_req <= 8 else "medium" if n_req <= 20 else "large"
    return ScopeSize(size=size, requirement_count=n_req, deliverable_count=n_del,
                     basis="requirement count: <=8 small, <=20 medium, otherwise large")


def _rule_complexity(n_req: int, techs: set[str], caps: set[str]) -> tuple[Complexity, str]:
    heavy = caps & {"systems-integration", "security-compliance", "ai-ml", "data-engineering"}
    points = n_req + 2 * len(techs) + 3 * len(heavy)
    level: Complexity = "low" if points < 15 else "medium" if points < 35 else "high"
    return level, (f"points = requirements ({n_req}) + 2 x technologies ({len(techs)}) + 3 x demanding "
                   f"capabilities ({len(heavy)}) = {points}; <15 low, <35 medium, otherwise high")


def _clip(text: str, n: int = 300) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def rule_based_analysis(text: str) -> RfpAnalysis:
    segments = segment_rfp(text)
    requirements: list[Requirement] = []
    deliverables: list[str] = []
    seen: set[str] = set()
    for seg in segments:
        if ADMIN_WORDS.search(seg.text):
            continue
        for sentence in SENTENCE.split(seg.text):
            s = sentence.strip()
            key = s.lower()
            if len(s.split()) < 4 or key in seen:
                continue
            if DELIVERABLE_WORDS.search(s) and len(deliverables) < 15:
                deliverables.append(_clip(s, 200))
                seen.add(key)
            elif REQ_WORDS.search(s) and len(requirements) < 30:
                requirements.append(Requirement(text=_clip(s), ref=seg.id))
                seen.add(key)
    techs = set(find_terms(text, "tech"))
    caps = set(find_terms(text, "cap"))
    industries = find_terms(text, "ind")
    industry = max(industries, key=industries.get) if industries else None
    complexity, reason = _rule_complexity(len(requirements), techs, caps)
    content = [s for s in segments if len(s.text.split()) > 8]
    summary = _clip(" ".join(s.text for s in content[:2]) if content else text, 500)
    warnings = ["analysis_rule_based"]
    if not requirements:
        warnings.append("no_requirements_found")
    return RfpAnalysis(
        summary=summary, requirements=requirements, deliverables=deliverables,
        technologies=sorted(techs), capabilities=sorted(caps), industry=industry,
        complexity=complexity, complexity_reason=reason,
        estimated_scope=_scope_size(len(requirements), len(deliverables)),
        source="rule_based", data_kind="rule_extracted", confidence="low", warnings=warnings,
    )


def validate_llm_analysis(raw: str, segments: list[Segment]) -> LlmAnalysis:
    parsed = LlmAnalysis.model_validate_json(raw)
    ids = {s.id for s in segments}
    bad = [r.ref for r in parsed.requirements if resolve_ref(r.ref, ids) is None]
    if bad:
        raise ValueError(f"requirements cite segments not in the RFP: {bad[:5]}")
    for r in parsed.requirements:
        r.ref = resolve_ref(r.ref, ids) or r.ref
    return parsed


def gemini_analysis(text: str, llm: LLMClient) -> RfpAnalysis:
    segments = segment_rfp(text)
    prompt = f"RFP, one segment per line, each starting with its id in square brackets:\n<<<\n{render_segments(segments)}\n>>>"
    schema = LlmAnalysis.model_json_schema()
    last = ""
    for _ in range(2):
        raw = llm.generate_json(SYSTEM, prompt + (f"\n\nYour previous answer was rejected: {last}" if last else ""), schema)
        try:
            a = validate_llm_analysis(raw, segments)
            break
        except (ValidationError, ValueError, json.JSONDecodeError) as exc:
            last = str(exc)[:400]
    else:
        raise LLMError("model output failed validation twice")
    techs = sorted(normalize_tags(a.technologies, "tech"))
    caps = sorted(normalize_tags(a.capabilities, "cap"))
    industry = sorted(normalize_tags([a.industry], "ind"))[0] if a.industry else None
    n_req = len(a.requirements)
    confidence = "medium" if n_req >= 3 else "low"
    return RfpAnalysis(
        summary=a.summary, requirements=a.requirements, deliverables=a.deliverables, technologies=techs,
        capabilities=caps, industry=industry, complexity=a.complexity, complexity_reason=a.complexity_reason,
        estimated_scope=_scope_size(n_req, len(a.deliverables)), source="gemini", data_kind="ai_generated",
        confidence=confidence, warnings=[] if n_req >= 3 else ["few_requirements"],
    )


def analyze_rfp(text: str, llm: LLMClient | None, consent: bool) -> RfpAnalysis:
    """Gemini only with consent and a configured key; otherwise (or on failure) the local extractor."""
    if llm is None or not consent:
        result = rule_based_analysis(text)
        result.warnings.append("ai_no_consent" if not consent else "ai_not_configured")
        return result
    try:
        return gemini_analysis(text, llm)
    except LLMError:
        result = rule_based_analysis(text)
        result.warnings.append("ai_failed_fallback")
        return result
