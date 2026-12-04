"""Yield-from-price solver: Newton-Raphson with guaranteed bisection fallback.

Dirty price is strictly decreasing in yield (every remaining cash flow is
non-negative and every discount factor shrinks as yield rises), so there
is exactly one root. A plain Newton step is tried every iteration but only
accepted if it lands strictly inside the current bracket; otherwise the
iteration falls back to a bisection step. This converges at Newton's speed
on well-behaved inputs while still being guaranteed to converge at all.
"""

from __future__ import annotations

import decimal
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal

from bondengine import DECIMAL_CONTEXT
from bondengine.instruments.termsheet import TermSheet
from bondengine.pricing.reference import (
    YieldConvention,
    accrued_interest,
    build_schedule,
    discount_cashflows,
)
from bondengine.schedule.generator import Schedule

PriceType = Literal["clean", "dirty"]

DEFAULT_PRICE_TOLERANCE = Decimal("1E-12")
DEFAULT_MAX_ITERATIONS = 100


class SolverError(RuntimeError):
    """Raised when the yield solver cannot bracket or converge to a root."""


@dataclass(frozen=True, slots=True)
class SolverResult:
    yield_rate: Decimal
    iterations: int
    converged_by: Literal["newton", "bisection"]


def _price_and_derivative(
    term_sheet: TermSheet,
    settlement_date: date,
    yield_rate: Decimal,
    yield_convention: YieldConvention,
    schedule: Schedule,
) -> tuple[Decimal, Decimal]:
    discounted = discount_cashflows(
        term_sheet, settlement_date, yield_rate, yield_convention, schedule
    )
    frequency = Decimal(term_sheet.frequency)
    price = Decimal(0)
    derivative = Decimal(0)
    for dc in discounted:
        price += dc.present_value
        n = dc.periods_from_settlement
        if yield_convention is YieldConvention.PERIODIC:
            derivative += dc.present_value * (-n) / (frequency + yield_rate)
        else:
            derivative += dc.present_value * (-(n / frequency)) / (Decimal(1) + yield_rate)
    return price, derivative


def _domain_floor(term_sheet: TermSheet, yield_convention: YieldConvention) -> Decimal:
    """An open lower bound on yield_rate so (1+y/f) or (1+y) stays positive."""
    if yield_convention is YieldConvention.PERIODIC:
        return -Decimal(term_sheet.frequency)
    return Decimal(-1)


def yield_from_price(
    term_sheet: TermSheet,
    settlement_date: date,
    target_price: Decimal,
    price_type: PriceType = "clean",
    yield_convention: YieldConvention = YieldConvention.PERIODIC,
    price_tolerance: Decimal = DEFAULT_PRICE_TOLERANCE,
    max_iterations: int = DEFAULT_MAX_ITERATIONS,
) -> SolverResult:
    with decimal.localcontext(DECIMAL_CONTEXT):
        schedule = build_schedule(term_sheet)
        if price_type == "clean":
            target_dirty = target_price + accrued_interest(term_sheet, settlement_date, schedule)
        else:
            target_dirty = target_price

        floor = _domain_floor(term_sheet, yield_convention)

        def error_at(y: Decimal) -> Decimal:
            price, _ = _price_and_derivative(
                term_sheet, settlement_date, y, yield_convention, schedule
            )
            return price - target_dirty

        # Bracket [lo, hi] such that error(lo) >= 0 >= error(hi); error is
        # strictly decreasing in y because price is.
        lo = Decimal(0)
        hi = Decimal("0.01")

        error_lo = error_at(lo)
        expansions = 0
        while error_lo < 0:
            lo = (lo + floor) / 2
            error_lo = error_at(lo)
            expansions += 1
            if expansions > max_iterations:
                raise SolverError(
                    f"could not bracket a yield below {lo}: target price {target_dirty} "
                    "may be unreachably high for this bond"
                )

        error_hi = error_at(hi)
        expansions = 0
        while error_hi > 0:
            hi *= 2
            error_hi = error_at(hi)
            expansions += 1
            if expansions > max_iterations:
                raise SolverError(
                    f"could not bracket a yield above {hi}: target price {target_dirty} "
                    "may be unreachably low for this bond"
                )

        y = (lo + hi) / Decimal(2)
        converged_by: Literal["newton", "bisection"] = "bisection"
        for iteration in range(1, max_iterations + 1):
            price, derivative = _price_and_derivative(
                term_sheet, settlement_date, y, yield_convention, schedule
            )
            error = price - target_dirty
            if abs(error) <= price_tolerance:
                return SolverResult(yield_rate=y, iterations=iteration, converged_by=converged_by)

            if error > 0:
                lo = y
            else:
                hi = y

            newton_y = y - error / derivative if derivative != 0 else None
            if newton_y is not None and lo < newton_y < hi:
                y = newton_y
                converged_by = "newton"
            else:
                y = (lo + hi) / Decimal(2)
                converged_by = "bisection"

        raise SolverError(
            f"yield solver did not converge within {max_iterations} iterations "
            f"(last bracket [{lo}, {hi}])"
        )
