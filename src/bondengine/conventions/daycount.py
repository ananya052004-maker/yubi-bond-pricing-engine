"""Day-count conventions: ACT_ACT_INDIA, ACT_ACT_ICMA, ACT_365F, ACT_360, THIRTY_360.

Every convention implements the same `fraction(start, end, context)` shape,
even conventions that ignore `context`, so the registry is uniform and a new
convention is a small, self-contained class plus one `.register()` call.
"""

from __future__ import annotations

import calendar as _calendar
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol

from bondengine.conventions.registry import Registry


@dataclass(frozen=True, slots=True)
class DayCountContext:
    """Extra information only some conventions need, beyond the two dates.

    ACT_ACT_ICMA needs the bounds of the *whole* coupon period and how many
    coupons are paid per year to turn "actual days elapsed" into a fraction
    of a year; conventions that don't need this simply ignore the context.
    """

    period_start: date
    period_end: date
    frequency: int


class DayCount(Protocol):
    def fraction(
        self, start: date, end: date, context: DayCountContext | None = None
    ) -> Decimal: ...


def _actual_days(start: date, end: date) -> int:
    return (end - start).days


def _contains_feb_29(start: date, end: date) -> bool:
    """True if the half-open range [start, end) contains a 29 February."""
    for year in range(start.year, end.year + 1):
        if _calendar.isleap(year):
            feb29 = date(year, 2, 29)
            if start <= feb29 < end:
                return True
    return False


class Actual365Fixed:
    def fraction(self, start: date, end: date, context: DayCountContext | None = None) -> Decimal:
        return Decimal(_actual_days(start, end)) / Decimal(365)


class Actual360:
    def fraction(self, start: date, end: date, context: DayCountContext | None = None) -> Decimal:
        return Decimal(_actual_days(start, end)) / Decimal(360)


class Thirty360:
    """30/360 Bond Basis (US / NASD), the simplest common 30/360 variant.

    TODO-VERIFY: other 30/360 variants exist (30E/360, 30E+/360) with
    slightly different end-of-month clamping. This one is adequate for
    registry/demo purposes; ACT_ACT_INDIA, not this, is the convention that
    actually matters for Indian corporate bonds (see docs/DECISIONS.md).
    """

    def fraction(self, start: date, end: date, context: DayCountContext | None = None) -> Decimal:
        d1, m1, y1 = start.day, start.month, start.year
        d2, m2, y2 = end.day, end.month, end.year
        if d1 == 31:
            d1 = 30
        if d2 == 31 and d1 == 30:
            d2 = 30
        days = 360 * (y2 - y1) + 30 * (m2 - m1) + (d2 - d1)
        return Decimal(days) / Decimal(360)


class ActualActualICMA:
    def fraction(self, start: date, end: date, context: DayCountContext | None = None) -> Decimal:
        if context is None:
            raise ValueError("ACT_ACT_ICMA requires a DayCountContext (period bounds + frequency)")
        period_days = _actual_days(context.period_start, context.period_end)
        elapsed = Decimal(_actual_days(start, end))
        return elapsed / (Decimal(period_days) * Decimal(context.frequency))


class ActualActualIndia:
    """ACT/ACT where the denominator is 366 iff 29 Feb falls in [start, end).

    TODO-VERIFY: this is the literal reading of the 2022 SEBI day-count
    clarification as summarised in the project brief (a single
    days-in-year denominator switched by Feb-29 presence), not the fuller
    ISDA Actual/Actual algorithm (which attributes each day to its own
    calendar year and can differ for periods spanning more than one year).
    For bond coupon periods, which are at most ~1 year, the two agree;
    confirm against the actual SEBI circular text before relying on this
    for a period longer than a year.
    """

    def fraction(self, start: date, end: date, context: DayCountContext | None = None) -> Decimal:
        days = _actual_days(start, end)
        denominator = 366 if _contains_feb_29(start, end) else 365
        return Decimal(days) / Decimal(denominator)


def actual_actual_isda_years(start: date, end: date) -> Decimal:
    """Real elapsed time in years, by the full ISDA Actual/Actual algorithm:
    each day is attributed to its own calendar year's length (366 or 365),
    so this is exact for a span of any length, including several years.

    This is deliberately not `ACT_ACT_INDIA` above (a single-denominator
    simplification, exact only up to about a year) or a fixed /365 (biased
    whenever the span contains a leap day). It is used for real-time risk
    measures (duration), not for a bond's own accrued-interest day count.
    """
    if start >= end:
        return Decimal(0)
    start_year, end_year = start.year, end.year
    if start_year == end_year:
        days_in_year = 366 if _calendar.isleap(start_year) else 365
        return Decimal((end - start).days) / Decimal(days_in_year)

    first_year_end = date(start_year + 1, 1, 1)
    days_in_start_year = 366 if _calendar.isleap(start_year) else 365
    total = Decimal((first_year_end - start).days) / Decimal(days_in_start_year)
    total += Decimal(end_year - start_year - 1)  # each whole intervening year is exactly 1.0
    last_year_start = date(end_year, 1, 1)
    days_in_end_year = 366 if _calendar.isleap(end_year) else 365
    total += Decimal((end - last_year_start).days) / Decimal(days_in_end_year)
    return total


DAYCOUNT_REGISTRY: Registry[DayCount] = Registry("day-count convention")
DAYCOUNT_REGISTRY.register("ACT_ACT_INDIA", ActualActualIndia())
DAYCOUNT_REGISTRY.register("ACT_ACT_ICMA", ActualActualICMA())
DAYCOUNT_REGISTRY.register("ACT_365F", Actual365Fixed())
DAYCOUNT_REGISTRY.register("ACT_360", Actual360())
DAYCOUNT_REGISTRY.register("THIRTY_360", Thirty360())
