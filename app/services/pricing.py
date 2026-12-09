"""The pricing engine. Plain functions, no AI, no web code, easy to test.

Model (all amounts in EGP):
    revenue   = price_usd * fx_rate
    labour    = base * (1 + payroll_increase)
    overhead  = overhead_pct * revenue
    margin    = revenue - labour - overhead
    surplus   = max(0, margin - target_margin * revenue)
    pool      = surplus * pool_share           (the retention pool)
Export-IT support is deliberately NOT here: it is paid after the year, so it is upside only.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

from app.core.config import PricingConfig
from app.schemas.quote import BarShares, QuoteRequest, QuoteResult, ScenarioCell

ZERO = Decimal(0)
ONE = Decimal(1)
CENT = Decimal("0.01")
BASIS = Decimal("0.0001")


def _money(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


def _ratio(x: Decimal) -> Decimal:
    return x.quantize(BASIS, rounding=ROUND_HALF_UP)


def price_quote(
    req: QuoteRequest,
    cfg: PricingConfig,
    *,
    labour_egp: Decimal | None = None,
    tools_egp: Decimal = ZERO,
    overhead_egp: Decimal | None = None,
    engineers: int | None = None,
    months: Decimal | None = None,
) -> QuoteResult:
    """Price a quote. By default labour is the flat base from the config. With `labour_egp` (from scoped
    hours) the labour is taken from there instead; `tools_egp` is a fixed cost that payroll increases do not touch."""
    revenue = req.price_usd * req.fx_rate
    base = cfg.labour_and_tools_base_egp if labour_egp is None else labour_egp
    labour = base * (ONE + req.payroll_increase)
    overhead = cfg.overhead_pct_of_revenue * revenue if overhead_egp is None else overhead_egp
    total = labour + tools_egp + overhead
    margin = revenue - total
    margin_pct = margin / revenue
    surplus = max(ZERO, margin - cfg.target_margin * revenue)
    pool = surplus * cfg.retention_pool_share
    per_engineer = pool / ((engineers or cfg.engineers) * (months or cfg.duration_months))

    return QuoteResult(
        revenue_egp=_money(revenue),
        labour_cost_egp=_money(labour),
        overhead_egp=_money(overhead),
        tools_cost_egp=_money(tools_egp),
        total_cost_egp=_money(total),
        margin_egp=_money(margin),
        margin_pct=_ratio(margin_pct),
        target_margin=cfg.target_margin,
        target_met=margin_pct >= cfg.target_margin,
        surplus_egp=_money(surplus),
        retention_pool_egp=_money(pool),
        per_engineer_monthly_egp=_money(per_engineer),
        bar=_bar_shares(labour, overhead + tools_egp, pool, revenue),
    )


def _bar_shares(labour: Decimal, overhead: Decimal, pool: Decimal, revenue: Decimal) -> BarShares:
    """Shares of revenue for the margin bar. `overhead` here means overhead plus tools. If costs exceed revenue, scale to fit 100%."""
    payroll = labour / revenue
    over = overhead / revenue
    costs = payroll + over
    if costs > ONE:
        payroll, over, costs = payroll / costs, over / costs, ONE
    margin_share = ONE - costs
    pool_share = min(pool / revenue, margin_share)
    return BarShares(
        payroll=_ratio(payroll),
        overhead=_ratio(over),
        retention_pool=_ratio(pool_share),
        kept_margin=_ratio(margin_share - pool_share),
    )


def scenario_grid(
    req: QuoteRequest,
    cfg: PricingConfig,
    fx_shifts: tuple[Decimal, ...] = (Decimal("-0.10"), ZERO, Decimal("0.10")),
    payroll_increases: tuple[Decimal, ...] = (ZERO, Decimal("0.15"), Decimal("0.30")),
    cost=None,
) -> list[ScenarioCell]:
    """Margin under FX moves (rows of the grid) and payroll increases (columns).

    With `cost` (a costing.ContractCost built from the scoped hours) every cell prices the ACTUAL scoped
    project: labour and overhead grow with payroll, tools stay fixed. Without it the legacy flat base is used,
    which is only meaningful for the old quote simulator."""
    cells: list[ScenarioCell] = []
    for increase in payroll_increases:
        for shift in fx_shifts:
            fx = _money(req.fx_rate * (ONE + shift))
            quote_req = QuoteRequest(price_usd=req.price_usd, fx_rate=fx, payroll_increase=increase)
            if cost is None:
                result = price_quote(quote_req, cfg)
            else:
                result = price_quote(quote_req, cfg, labour_egp=cost.labour, tools_egp=cost.tools,
                                     overhead_egp=cost.overhead_with_growth(increase))
            cells.append(
                ScenarioCell(
                    fx_rate=fx,
                    payroll_increase=increase,
                    margin_pct=result.margin_pct,
                    retention_pool_egp=result.retention_pool_egp,
                    target_met=result.target_met,
                )
            )
    return cells
