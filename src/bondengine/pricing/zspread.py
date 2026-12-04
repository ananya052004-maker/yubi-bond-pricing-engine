"""Z-spread: the constant spread over a benchmark zero curve that reprices
a bond to its actual market price.

A flat yield answers "what single compounding rate makes this bond's own
cash flows discount to its price" - useful, but it throws away the shape
of the market's own term structure. Z-spread instead asks: take a
benchmark zero curve (risk-free or AAA, say), add the *same* constant
spread to every point on it, and discount this bond's cash flows off
that curve+spread. The number that makes the discounted cash flows equal
the bond's price is its Z-spread - how much extra yield the market is
demanding for this bond's credit/liquidity risk, relative to the curve,
accounting for the curve's actual shape rather than a single number.

Not required by the brief's core spec; it's listed explicitly as a
stretch item ("Z-spread over a zero curve"), built here because the
reasoning behind it - matching discounting to the periodic/street
convention everywhere else in this engine - reuses machinery that
already exists (`reference.schedule_cashflows`, the safeguarded
Newton+bisection pattern from `solver.py`) rather than inventing a
parallel pricing path.
"""

from __future__ import annotations

import decimal
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from bondengine import DECIMAL_CONTEXT
from bondengine.instruments.termsheet import TermSheet
from bondengine.pricing.reference import ScheduledCashflow, schedule_cashflows
from bondengine.pricing.solver import DEFAULT_MAX_ITERATIONS, DEFAULT_PRICE_TOLERANCE, SolverError


@dataclass(frozen=True, slots=True)
class ZeroCurve:
    """A benchmark zero-coupon curve: `(tenor_years, periodic_zero_rate)`
    points, sorted by tenor, linearly interpolated between points and
    held flat beyond the ends - a standard, simple construction for a
    curve with only a handful of quoted tenors.

    Rates are periodic (same compounding frequency as the bond being
    priced against this curve), matching this engine's own "periodic
    yield, compounding at coupon frequency" convention throughout -
    see docs/DECISIONS.md.
    """

    points: tuple[tuple[Decimal, Decimal], ...]

    def __post_init__(self) -> None:
        if len(self.points) < 2:
            raise ValueError("a ZeroCurve needs at least 2 points to interpolate between")
        tenors = [tenor for tenor, _ in self.points]
        if tenors != sorted(tenors):
            raise ValueError("ZeroCurve points must be sorted by tenor")

    def rate_at(self, tenor_years: Decimal) -> Decimal:
        points = self.points
        if tenor_years <= points[0][0]:
            return points[0][1]
        if tenor_years >= points[-1][0]:
            return points[-1][1]
        for (t0, r0), (t1, r1) in zip(points, points[1:], strict=False):
            if t0 <= tenor_years <= t1:
                weight = (tenor_years - t0) / (t1 - t0)
                return r0 + weight * (r1 - r0)
        raise AssertionError(
            "unreachable: tenor within curve bounds but no bracketing points found"
        )


def _price_and_derivative(
    curve: ZeroCurve,
    spread: Decimal,
    scheduled: tuple[ScheduledCashflow, ...],
    frequency: Decimal,
) -> tuple[Decimal, Decimal]:
    price = Decimal(0)
    derivative = Decimal(0)
    for sc in scheduled:
        tenor_years = sc.periods_from_settlement / frequency
        rate = curve.rate_at(tenor_years) + spread
        discount_factor = (Decimal(1) + rate / frequency) ** (-sc.periods_from_settlement)
        present_value = sc.cashflow.total_amount * discount_factor
        price += present_value
        derivative += present_value * (-sc.periods_from_settlement) / (frequency + rate)
    return price, derivative


def price_with_zspread(
    term_sheet: TermSheet,
    settlement_date: date,
    curve: ZeroCurve,
    spread: Decimal,
) -> Decimal:
    """Dirty price, discounting each cash flow at `curve.rate_at(t) +
    spread`, periodic compounding at the bond's own frequency - same
    discounting style as `reference.discount_cashflows`'s periodic
    convention, just with a time-varying rate instead of one flat yield.
    """
    with decimal.localcontext(DECIMAL_CONTEXT):
        scheduled = schedule_cashflows(term_sheet, settlement_date)
        frequency = Decimal(term_sheet.frequency)
        price, _ = _price_and_derivative(curve, spread, scheduled, frequency)
        return price


def solve_zspread(
    term_sheet: TermSheet,
    settlement_date: date,
    curve: ZeroCurve,
    target_dirty_price: Decimal,
    price_tolerance: Decimal = DEFAULT_PRICE_TOLERANCE,
    max_iterations: int = DEFAULT_MAX_ITERATIONS,
) -> Decimal:
    """The flat spread (added uniformly to every curve point) that
    reprices the bond to `target_dirty_price` - the same safeguarded
    Newton + bisection pattern as `solver.yield_from_price`, with the
    curve-based analytic derivative above in place of the flat-yield one.
    """
    with decimal.localcontext(DECIMAL_CONTEXT):
        scheduled = schedule_cashflows(term_sheet, settlement_date)
        frequency = Decimal(term_sheet.frequency)

        def error_at(s: Decimal) -> Decimal:
            price, _ = _price_and_derivative(curve, s, scheduled, frequency)
            return price - target_dirty_price

        lo, hi = Decimal(0), Decimal("0.01")
        error_lo = error_at(lo)
        expansions = 0
        while error_lo < 0:
            lo -= Decimal("0.05")
            error_lo = error_at(lo)
            expansions += 1
            if expansions > max_iterations:
                raise SolverError(
                    f"could not bracket a z-spread below {lo}: target price "
                    f"{target_dirty_price} may be unreachably high for this bond/curve"
                )

        error_hi = error_at(hi)
        expansions = 0
        while error_hi > 0:
            hi *= 2
            error_hi = error_at(hi)
            expansions += 1
            if expansions > max_iterations:
                raise SolverError(
                    f"could not bracket a z-spread above {hi}: target price "
                    f"{target_dirty_price} may be unreachably low for this bond/curve"
                )

        spread = (lo + hi) / 2
        for _ in range(max_iterations):
            price, derivative = _price_and_derivative(curve, spread, scheduled, frequency)
            error = price - target_dirty_price
            if abs(error) <= price_tolerance:
                return spread
            if error > 0:
                lo = spread
            else:
                hi = spread
            newton_spread = spread - error / derivative if derivative != 0 else None
            spread = (
                newton_spread
                if newton_spread is not None and lo < newton_spread < hi
                else (lo + hi) / 2
            )

        raise SolverError(
            f"z-spread solver did not converge within {max_iterations} iterations "
            f"(last bracket [{lo}, {hi}])"
        )
