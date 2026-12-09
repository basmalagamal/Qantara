"""Routes for the five financial tools, our own unit economics, the assumptions registry and the one-call orchestrator."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.config import PricingConfig, Settings, get_pricing_config, get_settings, load_raw_config
from app.schemas.deals import DealRequest, DealResult
from app.schemas.engines import (
    BreakEvenRequest, BreakEvenResult, CapacityRequest, CapacityResult, CashRequest, CashResult, CorridorRequest,
    CorridorResult, RetentionRequest, RetentionResult, StartupRequest, StartupResult,
)
from app.services.assumptions import AssumptionView, build_views, load_registry
from app.services.capacity import capacity_floor
from app.services.cash import cash_curve
from app.services.corridor import price_corridor
from app.services.costing import employer_cost_per_month
from app.services.deals import analyze_deal
from app.services.retention import retention_plan
from app.services.risk import analyze_break_even
from app.services.startup import unit_economics

router = APIRouter(tags=["finance"])
Config = Annotated[PricingConfig, Depends(get_pricing_config)]
Conf = Annotated[Settings, Depends(get_settings)]


def _views(settings: Settings) -> tuple[list[AssumptionView], dict]:
    raw = load_raw_config(settings.data_dir / "config.json")
    return build_views(load_registry(settings.data_dir / "assumptions.json"), raw), raw


@router.get("/assumptions")
def assumptions(settings: Conf) -> list[AssumptionView]:
    """Every number with its value, label (SOURCED, DERIVED, KNOB or YOURS), source and date."""
    return _views(settings)[0]


@router.post("/risk/break-even")
def break_even(req: BreakEvenRequest, cfg: Config) -> BreakEvenResult:
    return analyze_break_even(req, cfg)


@router.post("/cash/curve")
def cash(req: CashRequest, cfg: Config) -> CashResult:
    return cash_curve(req, cfg)


@router.post("/pricing/corridor")
def corridor(req: CorridorRequest, cfg: Config) -> CorridorResult:
    rc = cfg.rate_card
    senior = employer_cost_per_month(rc.monthly_gross_egp["senior"], rc) / rc.billable_hours_per_month
    return price_corridor(req, cfg, senior)


@router.post("/capacity/floor")
def capacity(req: CapacityRequest, cfg: Config) -> CapacityResult:
    rc = cfg.rate_card
    return capacity_floor(req, cfg, employer_cost_per_month(rc.monthly_gross_egp["mid"], rc))


@router.post("/retention/plan")
def retention(req: RetentionRequest, cfg: Config) -> RetentionResult:
    return retention_plan(req, cfg)


@router.post("/startup/unit-economics")
def startup(req: StartupRequest, cfg: Config) -> StartupResult:
    """Our own company's economics for the pitch deck, with benchmark defaults."""
    return unit_economics(req, cfg)


@router.post("/deals/analyze")
def analyze(req: DealRequest, cfg: Config, settings: Conf) -> DealResult:
    views, raw = _views(settings)
    return analyze_deal(req, cfg, views, raw.get("usd_egp", {}).get("as_of"))
