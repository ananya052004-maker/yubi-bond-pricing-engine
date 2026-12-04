"""Macaulay/modified duration, convexity, PV01 - analytic and bump-and-reprice.

Macaulay duration is the present-value-weighted average time to each cash
flow, in years. Modified duration and convexity come from the exact first
and second derivatives of the same discounting formula `reference.py`
uses to price, so they are consistent with the price by construction, not
just approximately so. PV01 is computed the "real" way, by actually
repricing at yield+1bp, not just from the linear duration approximation;
`modified_duration_bump` (a central-difference estimate) exists purely to
cross-check the analytic `modified_duration` in tests.
"""

from __future__ import annotations

import decimal
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from bondengine import DECIMAL_CONTEXT
from bondengine.conventions.daycount import actual_actual_isda_years
from bondengine.instruments.termsheet import TermSheet
from bondengine.pricing.reference import YieldConvention, build_schedule, discount_cashflows
from bondengine.schedule.generator import Schedule

DEFAULT_BUMP = Decimal("0.0001")  # 1 basis point


@dataclass(frozen=True, slots=True)
class RiskMeasures:
    macaulay_duration: Decimal
    modified_duration: Decimal
    convexity: Decimal
    pv01: Decimal  # price decrease for a 1bp yield increase (bump-and-reprice)


def _dirty_price(
    term_sheet: TermSheet,
    settlement_date: date,
    yield_rate: Decimal,
    yield_convention: YieldConvention,
    schedule: Schedule,
) -> Decimal:
    discounted = discount_cashflows(
        term_sheet, settlement_date, yield_rate, yield_convention, schedule
    )
    return sum((dc.present_value for dc in discounted), start=Decimal(0))


def compute_risk(
    term_sheet: TermSheet,
    settlement_date: date,
    yield_rate: Decimal,
    yield_convention: YieldConvention = YieldConvention.PERIODIC,
    bump: Decimal = DEFAULT_BUMP,
) -> RiskMeasures:
    with decimal.localcontext(DECIMAL_CONTEXT):
        schedule = build_schedule(term_sheet)
        discounted = discount_cashflows(
            term_sheet, settlement_date, yield_rate, yield_convention, schedule
        )
        frequency = Decimal(term_sheet.frequency)
        price = sum((dc.present_value for dc in discounted), start=Decimal(0))

        weighted_time = Decimal(0)
        first_derivative = Decimal(0)
        second_derivative = Decimal(0)
        for dc in discounted:
            n = dc.periods_from_settlement
            # Real elapsed calendar time, not `n / frequency`: those only
            # coincide for a regular period. A stub period is still
            # discounted as "one formal period" worth of compounding (see
            # reference.py), but its actual calendar length can be very
            # different from 1/frequency years - e.g. a 1-month stub under
            # annual frequency. Macaulay duration is a real-time measure,
            # so it must use real days elapsed, not the discounting axis.
            # See docs/AI_AUDIT.md, Phase 5.
            real_years = actual_actual_isda_years(settlement_date, dc.period.period_end_due)
            weighted_time += dc.present_value * real_years
            if yield_convention is YieldConvention.PERIODIC:
                denom = frequency + yield_rate
                first_derivative += dc.present_value * (-n) / denom
                second_derivative += dc.present_value * n * (n + 1) / denom**2
            else:
                m = n / frequency
                denom = Decimal(1) + yield_rate
                first_derivative += dc.present_value * (-m) / denom
                second_derivative += dc.present_value * m * (m + 1) / denom**2

        macaulay_duration = weighted_time / price
        modified_duration = -first_derivative / price
        convexity = second_derivative / price

        bumped_price = _dirty_price(
            term_sheet, settlement_date, yield_rate + bump, yield_convention, schedule
        )
        pv01 = price - bumped_price

        return RiskMeasures(
            macaulay_duration=macaulay_duration,
            modified_duration=modified_duration,
            convexity=convexity,
            pv01=pv01,
        )


def modified_duration_bump(
    term_sheet: TermSheet,
    settlement_date: date,
    yield_rate: Decimal,
    yield_convention: YieldConvention = YieldConvention.PERIODIC,
    bump: Decimal = DEFAULT_BUMP,
) -> Decimal:
    """Central-difference modified duration, to cross-check the analytic value."""
    with decimal.localcontext(DECIMAL_CONTEXT):
        schedule = build_schedule(term_sheet)
        price_up = _dirty_price(
            term_sheet, settlement_date, yield_rate + bump, yield_convention, schedule
        )
        price_down = _dirty_price(
            term_sheet, settlement_date, yield_rate - bump, yield_convention, schedule
        )
        price_mid = _dirty_price(
            term_sheet, settlement_date, yield_rate, yield_convention, schedule
        )
        return -(price_up - price_down) / (Decimal(2) * bump) / price_mid
