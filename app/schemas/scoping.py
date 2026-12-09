from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.scope import ScopeResult


class ScopeRequest(BaseModel):
    """Send exactly one of: rfp_id (a file in data/) or text (pasted RFP)."""

    model_config = ConfigDict(extra="forbid")

    rfp_id: str | None = Field(default=None, pattern=r"^[a-z0-9_-]{1,40}$")
    text: str | None = Field(default=None, min_length=50, max_length=60_000)
    use_cache: bool = False  # demo safety switch: skip the model and use the saved scope

    @model_validator(mode="after")
    def _exactly_one_source(self) -> "ScopeRequest":
        if (self.rfp_id is None) == (self.text is None):
            raise ValueError("send exactly one of rfp_id or text")
        return self


class SimilarProject(BaseModel):
    id: str
    title: str
    estimated_hours: int
    actual_hours: int
    similarity: float


class UncitedSegment(BaseModel):
    id: str
    snippet: str


class Coverage(BaseModel):
    content_segments: int
    cited_segments: int
    uncited_preview: list[UncitedSegment]  # longest segments no item cites. May be administrative text.


class HoursRange(BaseModel):
    optimistic: float
    expected: float
    pessimistic: float


class ScopeResponse(BaseModel):
    scope: ScopeResult
    source: Literal["gemini", "cache", "cache_fallback"]
    raw_expected_hours: float
    calibration_factor: float
    calibrated_hours: float
    calibrated_range: HoursRange  # optimistic / expected / pessimistic totals, each x calibration factor.
    # Send these three numbers to POST /api/v1/quotes/from-hours to get a price range.
    needs_senior_review: bool  # based on adjusted_confidence, not on the model's own number
    confidence_gate: float
    adjusted_confidence: float
    evidence_strength: Literal["strong", "weak", "none", "unknown"]
    implied_engineers: float  # calibrated hours / (duration weeks x hours per engineer-week)
    assumed_engineers: int  # what the pricing configuration assumes
    citations: dict[str, str]  # segment id -> first words, so a reader can check every citation
    coverage: Coverage
    similar_projects: list[SimilarProject]
    warnings: list[str] = Field(default_factory=list)


class TermsRequest(BaseModel):
    """Send exactly one of: rfp_id (a file in data/) or text (pasted RFP)."""

    model_config = ConfigDict(extra="forbid")

    rfp_id: str | None = Field(default=None, pattern=r"^[a-z0-9_-]{1,40}$")
    text: str | None = Field(default=None, min_length=50, max_length=60_000)

    @model_validator(mode="after")
    def _exactly_one_source(self) -> "TermsRequest":
        if (self.rfp_id is None) == (self.text is None):
            raise ValueError("send exactly one of rfp_id or text")
        return self
