"""Yield-scenario sweep: price and risk at a base yield plus/minus a set
of shocks, in one call.

No new math - this composes `reference.price_from_yield` and
`risk.compute_risk`, which are already individually tested, across a
list of yield shocks (in basis points). It exists because "how does this
bond's price and risk change if the market yield moves" is a question an
investor actually asks, and answering it by hand means calling the
pricer and the risk calculator once per scenario and assembling the
table yourself - this just does that assembly.
"""

from __future__ import annotations

import decimal
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from bondengine import DECIMAL_CONTEXT
from bondengine.instruments.termsheet import TermSheet
from bondengine.pricing.reference import YieldConvention, price_from_yield
from bondengine.pricing.risk import compute_risk

DEFAULT_SHOCKS_BPS: tuple[Decimal, ...] = (
    Decimal(-200),
    Decimal(-100),
    Decimal(-50),
    Decimal(0),
    Decimal(50),
    Decimal(100),
    Decimal(200),
)


@dataclass(frozen=True, slots=True)
class ScenarioResult:
    yield_shock_bps: Decimal
    yield_rate: Decimal
    clean_price: Decimal
    dirty_price: Decimal
    modified_duration: Decimal
    convexity: Decimal
    pv01: Decimal


def compute_risk_scenarios(
    term_sheet: TermSheet,
    settlement_date: date,
    base_yield: Decimal,
    yield_convention: YieldConvention = YieldConvention.PERIODIC,
    shocks_bps: tuple[Decimal, ...] = DEFAULT_SHOCKS_BPS,
) -> tuple[ScenarioResult, ...]:
    """Price and risk at `base_yield + shock`, for each shock in
    `shocks_bps` (basis points, 1bp = 0.0001). Shocks are not required to
    be sorted; results are returned in the same order they were given.
    """
    with decimal.localcontext(DECIMAL_CONTEXT):
        results = []
        for shock_bps in shocks_bps:
            yield_rate = base_yield + shock_bps / Decimal(10000)
            price = price_from_yield(term_sheet, settlement_date, yield_rate, yield_convention)
            risk = compute_risk(term_sheet, settlement_date, yield_rate, yield_convention)
            results.append(
                ScenarioResult(
                    yield_shock_bps=shock_bps,
                    yield_rate=yield_rate,
                    clean_price=price.clean_price,
                    dirty_price=price.dirty_price,
                    modified_duration=risk.modified_duration,
                    convexity=risk.convexity,
                    pv01=risk.pv01,
                )
            )
        return tuple(results)
