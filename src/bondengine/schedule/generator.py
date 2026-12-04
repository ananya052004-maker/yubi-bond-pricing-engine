"""Backward schedule generation with stub handling.

Returns unadjusted due dates and adjusted payment dates, so the two SEBI
RFQ schedules (yield<->price on due dates, actual cash on payment dates)
are always generated together and can never drift apart.
"""

from __future__ import annotations

import calendar as _stdlib_calendar
from dataclasses import dataclass
from datetime import date
from typing import Literal

from bondengine.calendars.calendar import HolidayCalendar
from bondengine.conventions.business_day import BusinessDayConvention


def shift_months(day: date, months: int) -> date:
    """Shift `day` by a whole number of months, clamping to the shifted
    month's last day if `day`'s day-of-month doesn't exist there.

    E.g. 31 Jan shifted by +1 month is 28/29 Feb, not an invalid date.
    Note this is not always invertible: 31 Mar shifted by -1 month is
    28/29 Feb, and shifting that forward by +1 month gives 28/29 Mar, not
    31 Mar back. Schedule generation below only ever shifts in one
    direction (backward from maturity) per date, so this asymmetry never
    bites — every interior due date is produced by exactly one shift.
    """
    month_index = day.month - 1 + months
    year = day.year + month_index // 12
    month = month_index % 12 + 1
    last_day_of_month = _stdlib_calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last_day_of_month))


@dataclass(frozen=True, slots=True)
class SchedulePeriod:
    """One accrual period: unadjusted bounds plus the adjusted payment date."""

    period_start_due: date
    period_end_due: date
    payment_date: date
    is_stub: bool


@dataclass(frozen=True, slots=True)
class Schedule:
    periods: tuple[SchedulePeriod, ...]

    @property
    def due_dates(self) -> tuple[date, ...]:
        return tuple(p.period_end_due for p in self.periods)

    @property
    def payment_dates(self) -> tuple[date, ...]:
        return tuple(p.payment_date for p in self.periods)


def generate_schedule(
    issue_date: date,
    maturity_date: date,
    frequency: int,
    calendar: HolidayCalendar,
    business_day_convention: BusinessDayConvention,
    first_coupon_date: date | None = None,
    front_stub: Literal["short", "long"] = "short",
) -> Schedule:
    """Generate the full coupon schedule backward from `maturity_date`.

    `first_coupon_date`, if given, fixes the due date of the first coupon
    explicitly (for an odd first period whose length can't be inferred).
    Otherwise the front period is a short stub by default, or merged into
    a long stub if `front_stub="long"`.
    """
    if maturity_date <= issue_date:
        raise ValueError(f"maturity_date ({maturity_date}) must be after issue_date ({issue_date})")
    if frequency < 1:
        raise ValueError("frequency must be a positive number of coupons per year")
    if 12 % frequency != 0:
        raise ValueError(f"frequency {frequency} must evenly divide 12 months")
    if first_coupon_date is not None and not (issue_date < first_coupon_date <= maturity_date):
        raise ValueError(
            f"first_coupon_date ({first_coupon_date}) must be strictly after issue_date "
            f"({issue_date}) and on or before maturity_date ({maturity_date})"
        )

    months_per_period = 12 // frequency
    front_boundary = first_coupon_date if first_coupon_date is not None else issue_date

    due_dates_desc = [maturity_date]
    cursor = maturity_date
    while True:
        prev = shift_months(cursor, -months_per_period)
        if prev <= front_boundary:
            break
        due_dates_desc.append(prev)
        cursor = prev
    due_dates = list(reversed(due_dates_desc))

    if first_coupon_date is not None:
        due_dates = [first_coupon_date, *due_dates]
    elif front_stub == "long" and len(due_dates) >= 2:
        due_dates = due_dates[1:]

    period_starts = [issue_date, *due_dates[:-1]]
    periods = []
    for start, end in zip(period_starts, due_dates, strict=True):
        is_stub = shift_months(end, -months_per_period) != start
        payment_date = business_day_convention.adjust(end, calendar)
        periods.append(SchedulePeriod(start, end, payment_date, is_stub))

    return Schedule(tuple(periods))
