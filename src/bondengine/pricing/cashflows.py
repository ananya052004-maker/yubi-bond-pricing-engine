"""Coupon and principal cash-flow amounts per period, per 100 face value.

Bond prices are always quoted per 100 of face value regardless of a bond's
actual `face_value` (that field is kept on `TermSheet` for descriptive
completeness; it does not currently scale any computed price — see
docs/DECISIONS.md).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from bondengine.conventions.daycount import DayCount, DayCountContext
from bondengine.schedule.generator import Schedule, SchedulePeriod

PAR = Decimal(100)


@dataclass(frozen=True, slots=True)
class Cashflow:
    period: SchedulePeriod
    coupon_amount: Decimal
    principal_amount: Decimal

    @property
    def total_amount(self) -> Decimal:
        return self.coupon_amount + self.principal_amount


def build_cashflows(
    schedule: Schedule, coupon_rate: Decimal, frequency: int, day_count: DayCount
) -> tuple[Cashflow, ...]:
    """Build each period's coupon + principal amount, per 100 face value.

    Regular periods get the fixed amount `coupon_rate/frequency * 100`, so
    every regular coupon is identical — this is what keeps the par
    invariant (coupon == yield => price == 100) exactly true. Only a stub
    period's coupon is prorated, by that period's own day-count fraction
    of a year.
    """
    regular_coupon = coupon_rate / Decimal(frequency) * PAR
    last_index = len(schedule.periods) - 1

    cashflows = []
    for index, period in enumerate(schedule.periods):
        if period.is_stub:
            context = DayCountContext(period.period_start_due, period.period_end_due, frequency)
            period_fraction = day_count.fraction(
                period.period_start_due, period.period_end_due, context
            )
            coupon_amount = coupon_rate * period_fraction * PAR
        else:
            coupon_amount = regular_coupon
        principal_amount = PAR if index == last_index else Decimal(0)
        cashflows.append(Cashflow(period, coupon_amount, principal_amount))
    return tuple(cashflows)
