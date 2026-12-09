"""Settings and business assumptions.

Two different things live here on purpose:
- Settings: machine/environment values (API keys, folders). Come from env vars or .env.
- PricingConfig: business assumptions (overhead, target margin...). Come from data/config.json,
  so a non-programmer can change them without touching code.
"""
from __future__ import annotations

import json
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    data_dir: Path = ROOT / "data"
    gemini_api_key: str | None = None  # needed for live scoping, not for pricing
    gemini_model: str = "gemini-3.6-flash"  # check the current free-tier name in Google AI Studio
    retriever: Literal["chroma", "keyword"] = "chroma"
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    # ^ 50+ languages including Arabic, 384 dimensions, small enough for a laptop CPU
    # Marketplace (Qantara): database, uploads, sessions
    database_url: str = f"sqlite:///{(ROOT / 'data' / 'qantara.db').as_posix()}"
    upload_dir: Path = ROOT / "data" / "uploads"
    max_upload_mb: int = 10
    cookie_secure: bool = False
    session_hours: int = 12

    @property
    def chroma_dir(self) -> Path:
        return self.data_dir / "chroma"


Level = Literal["junior", "mid", "senior"]


class RateCard(BaseModel):
    """What an hour of delivery work costs the agency (Scenario Pack v1).

    Employer cost per month = gross pay + social insurance on the capped wage + other on-costs.
    """

    confirmed: bool = False
    note: str = ""
    monthly_gross_egp: dict[Level, Decimal] = {"junior": Decimal(16000), "mid": Decimal(30000), "senior": Decimal(52000)}
    team_mix: dict[Level, Decimal] = {"junior": Decimal("0.3"), "mid": Decimal("0.5"), "senior": Decimal("0.2")}
    social_insurance_rate: Decimal = Field(default=Decimal("0.1875"), ge=0, le=1)  # employer share, Egypt 2026
    social_insurance_cap_egp: Decimal = Field(default=Decimal(16700), gt=0)  # insurable wage cap per month, 2026
    other_on_costs_pct: Decimal = Field(default=Decimal("0.10"), ge=0, le=1)  # medical insurance etc. (assumption)
    available_hours_per_month: Decimal = Field(default=Decimal(167), gt=0)  # 2,000 hours a year / 12
    billable_hours_per_month: Decimal = Field(default=Decimal(113), gt=0)  # 67.6% utilization of the above
    tools_and_cloud_egp: Decimal = Field(default=Decimal(24000), ge=0)

    @model_validator(mode="after")
    def _mix_is_complete(self) -> "RateCard":
        if set(self.team_mix) != {"junior", "mid", "senior"} or set(self.monthly_gross_egp) != set(self.team_mix):
            raise ValueError("rate card needs junior, mid and senior in both pay and team mix")
        if abs(sum(self.team_mix.values()) - 1) > Decimal("0.001"):
            raise ValueError("team mix must add up to 1")
        return self


class OverheadCfg(BaseModel):
    """Overhead is allocated per billable hour, not as a percent of revenue."""

    ratio_of_labour: Decimal = Field(default=Decimal("0.685"), ge=0)  # derived from SPI 2026 benchmarks
    monthly_egp: Decimal | None = Field(default=None, ge=0)  # if set, overrides the ratio
    engineers: int = Field(default=10, gt=0)  # agency size, used with monthly_egp and for retention
    scales_with_payroll: bool = True  # overhead rises with payroll growth


class ScenarioCfg(BaseModel):
    fx_rates: list[Decimal] = [Decimal(50), Decimal("55.75"), Decimal(60)]
    payroll_growth: list[Decimal] = [Decimal(0), Decimal("0.16"), Decimal("0.22")]
    payment_delay_days: list[int] = [30, 60, 90]


class PolicyCfg(BaseModel):
    bench_factor: Decimal = Field(default=Decimal("0.5"), ge=0, le=1)
    windfall_cap: Decimal = Field(default=Decimal("0.10"), ge=0, le=1)  # most an engineer-share of a windfall may be
    indexation_mode: Literal["none", "symmetric", "one_way"] = "one_way"


class CapacityCfg(BaseModel):
    utilization_now: Decimal = Field(default=Decimal("0.676"), ge=0, le=1)
    utilization_target: Decimal = Field(default=Decimal("0.75"), ge=0, le=1)
    recruiting_months: Decimal = Field(default=Decimal(1), ge=0)
    ramp_months: Decimal = Field(default=Decimal(2), ge=0)
    ramp_productivity: Decimal = Field(default=Decimal("0.5"), ge=0, le=1)


class CorridorCfg(BaseModel):
    rate_low_usd: Decimal = Field(default=Decimal(25), gt=0)
    rate_mid_usd: Decimal = Field(default=Decimal(37), gt=0)
    rate_high_usd: Decimal = Field(default=Decimal(49), gt=0)
    bid_hours: Decimal = Field(default=Decimal(33), gt=0)
    win_rate: Decimal = Field(default=Decimal("0.39"), gt=0, le=1)


class RetentionCfg(BaseModel):
    turnover: Decimal = Field(default=Decimal("0.10"), gt=0, le=1)
    replacement_cost_factor: Decimal = Field(default=Decimal("0.8"), gt=0)
    programme_effect: Decimal = Field(default=Decimal("0.30"), gt=0, le=1)


class Milestone(BaseModel):
    month: int = Field(ge=0, le=60)
    pct: Decimal = Field(gt=0, le=1)


class CashCfg(BaseModel):
    milestones: list[Milestone] = [Milestone(month=0, pct=Decimal("0.3")), Milestone(month=2, pct=Decimal("0.4")),
                                   Milestone(month=4, pct=Decimal("0.3"))]
    delivery_months: int = Field(default=4, ge=1, le=60)
    bad_debt_probability: Decimal = Field(default=Decimal(0), ge=0, le=1)


class StartupCfg(BaseModel):
    """Our own company (Lens B), for the pitch. Not used by the agency engines."""

    price_usd: Decimal = Field(default=Decimal(199), gt=0)
    variable_cost_usd: Decimal = Field(default=Decimal("7.5"), ge=0)
    monthly_churn: Decimal = Field(default=Decimal("0.035"), gt=0, le=1)
    cac_payback_months: Decimal = Field(default=Decimal(11), gt=0)
    fixed_costs_usd: Decimal = Field(default=Decimal(3000), ge=0)


class PricingConfig(BaseModel):
    """Assumptions. Values come from data/config.json. They are benchmarks and knobs, not facts about your agency."""

    default_price_usd: Decimal = Field(gt=0)
    default_fx: Decimal = Field(gt=0)
    # Legacy flat-base model, used only by the first quote simulator endpoints (/quotes, /quotes/scenarios).
    labour_and_tools_base_egp: Decimal = Field(gt=0)
    default_payroll_increase: Decimal = Field(ge=0, le=1)
    overhead_pct_of_revenue: Decimal = Field(ge=0, lt=1)
    retention_pool_share: Decimal = Field(ge=0, le=1)
    engineers: int = Field(gt=0)
    duration_months: int = Field(gt=0)
    # Shared by old and new models
    target_margin: Decimal = Field(ge=0, lt=1)
    hours_per_engineer_week: Decimal = Field(default=Decimal(40), gt=0)
    confidence_gate: Decimal = Field(default=Decimal("0.70"), ge=0, le=1)
    # Scenario Pack v1
    rate_card: RateCard = Field(default_factory=RateCard)
    overhead: OverheadCfg = Field(default_factory=OverheadCfg)
    scenarios: ScenarioCfg = Field(default_factory=ScenarioCfg)
    policy: PolicyCfg = Field(default_factory=PolicyCfg)
    capacity: CapacityCfg = Field(default_factory=CapacityCfg)
    corridor: CorridorCfg = Field(default_factory=CorridorCfg)
    retention: RetentionCfg = Field(default_factory=RetentionCfg)
    cash: CashCfg = Field(default_factory=CashCfg)
    startup: StartupCfg = Field(default_factory=StartupCfg)


def load_raw_config(path: Path) -> dict:
    """The config file as plain JSON (floats, not Decimals), for showing values next to their sources."""
    return json.loads(path.read_text(encoding="utf-8"))


def load_pricing_config(path: Path) -> PricingConfig:
    # parse_float=Decimal keeps 0.10 exactly 0.10 (no binary float noise).
    raw = json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
    sections = ("rate_card", "overhead", "scenarios", "policy", "capacity", "corridor", "retention", "cash", "startup")
    return PricingConfig(
        default_fx=raw["usd_egp"]["value"],
        confidence_gate=raw.get("confidence_gate", Decimal("0.70")),
        **{name: raw.get(name, {}) for name in sections},
        **raw["pricing"],
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def get_pricing_config() -> PricingConfig:
    return load_pricing_config(get_settings().data_dir / "config.json")
