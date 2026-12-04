"""Exact Decimal reference pricer: dirty price, accrued interest, clean price.

This module is the one place that turns a `TermSheet` + settlement date +
yield into numbers; `explain.py` reuses `discount_cashflows` below rather
than recomputing anything, so the price and its explanation can never
disagree (see the `sum of cash-flow PVs == dirty price` invariant).
"""

from __future__ import annotations

import decimal
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum

from bondengine import DECIMAL_CONTEXT
from bondengine.calendars.calendar import HolidayCalendar, load_calendar
from bondengine.conventions.business_day import BUSINESS_DAY_REGISTRY, BusinessDayConvention
from bondengine.conventions.daycount import DAYCOUNT_REGISTRY, DayCount, DayCountContext
from bondengine.instruments.termsheet import TermSheet
from bondengine.pricing.cashflows import Cashflow, build_cashflows
from bondengine.schedule.generator import Schedule, SchedulePeriod, generate_schedule


class YieldConvention(StrEnum):
    """TODO-VERIFY: PERIODIC is assumed to be the market default for Indian
    corporate bonds (coupon-frequency compounding, the "Street convention"
    used by most bond markets) rather than ANNUAL_EFFECTIVE (XIRR-style
    annual compounding). Confirm against FIMMDA/FBIL convention before
    relying on PERIODIC as a silent default in a live context.
    """

    PERIODIC = "periodic"
    ANNUAL_EFFECTIVE = "annual_effective"


@dataclass(frozen=True, slots=True)
class PricingResult:
    clean_price: Decimal
    dirty_price: Decimal
    accrued_interest: Decimal


@dataclass(frozen=True, slots=True)
class DiscountedCashflow:
    period: SchedulePeriod
    cashflow: Cashflow
    period_day_count_fraction: Decimal
    periods_from_settlement: Decimal
    discount_factor: Decimal
    present_value: Decimal


@dataclass(frozen=True, slots=True)
class ScheduledCashflow:
    """A remaining cash flow with its `periods_from_settlement` already
    computed, but not yet discounted by anything - the shared input both
    `discount_cashflows` (flat yield) and `zspread.py` (benchmark curve +
    spread) build their own discounting on top of.
    """

    period: SchedulePeriod
    cashflow: Cashflow
    period_day_count_fraction: Decimal
    periods_from_settlement: Decimal


def resolve_conventions(
    term_sheet: TermSheet,
) -> tuple[HolidayCalendar, BusinessDayConvention, DayCount]:
    calendar = load_calendar(term_sheet.calendar_name)
    business_day_convention = BUSINESS_DAY_REGISTRY.get(term_sheet.business_day_convention)
    day_count = DAYCOUNT_REGISTRY.get(term_sheet.day_count)
    return calendar, business_day_convention, day_count


def build_schedule(term_sheet: TermSheet) -> Schedule:
    calendar, business_day_convention, _ = resolve_conventions(term_sheet)
    return generate_schedule(
        issue_date=term_sheet.issue_date,
        maturity_date=term_sheet.maturity_date,
        frequency=term_sheet.frequency,
        calendar=calendar,
        business_day_convention=business_day_convention,
        first_coupon_date=term_sheet.first_coupon_date,
        front_stub=term_sheet.front_stub,
    )


def _current_period_index(schedule: Schedule, settlement_date: date) -> int:
    for index, period in enumerate(schedule.periods):
        if period.period_end_due > settlement_date:
            return index
    raise ValueError(
        f"settlement_date ({settlement_date}) must be strictly before the bond's "
        f"maturity_date ({schedule.periods[-1].period_end_due})"
    )


def _current_period_fractions(
    period: SchedulePeriod, settlement_date: date, frequency: int, day_count: DayCount
) -> tuple[Decimal, Decimal]:
    """(elapsed, full) day-count fractions of the period containing settlement."""
    context = DayCountContext(period.period_start_due, period.period_end_due, frequency)
    elapsed = day_count.fraction(period.period_start_due, settlement_date, context)
    full = day_count.fraction(period.period_start_due, period.period_end_due, context)
    return elapsed, full


def accrued_interest(
    term_sheet: TermSheet, settlement_date: date, schedule: Schedule | None = None
) -> Decimal:
    """`coupon_rate * day_count.fraction(period_start, settlement) * 100` -
    direct multiplication by the elapsed year-fraction, not a ratio
    against the period's own length.

    For ACT_ACT_ICMA the two are mathematically identical (that
    convention's fraction() is defined relative to the period, so the
    period length cancels). For the "fixed" conventions (ACT_365F,
    ACT_360, ACT_ACT_INDIA, THIRTY_360) they are not: a real period's
    actual length is rarely an exact multiple of the convention's
    denominator (e.g. a 182-day semiannual period vs. ACT_365F's fixed
    365), and the standard/market convention - confirmed against
    QuantLib, see docs/AI_AUDIT.md Phase 7 - is this direct formula, with
    no reference to the period's own length at all.
    """
    with decimal.localcontext(DECIMAL_CONTEXT):
        if settlement_date < term_sheet.issue_date:
            raise ValueError(
                f"settlement_date ({settlement_date}) must be on or after "
                f"issue_date ({term_sheet.issue_date})"
            )
        _, _, day_count = resolve_conventions(term_sheet)
        schedule = schedule if schedule is not None else build_schedule(term_sheet)
        index = _current_period_index(schedule, settlement_date)
        period = schedule.periods[index]
        context = DayCountContext(
            period.period_start_due, period.period_end_due, term_sheet.frequency
        )
        elapsed_year_fraction = day_count.fraction(
            period.period_start_due, settlement_date, context
        )
        return term_sheet.coupon_rate * elapsed_year_fraction * Decimal(100)


def schedule_cashflows(
    term_sheet: TermSheet, settlement_date: date, schedule: Schedule | None = None
) -> tuple[ScheduledCashflow, ...]:
    """Every remaining cash flow as of `settlement_date`, with
    `periods_from_settlement` computed but nothing discounted yet.

    This is the one place that walks the schedule and decides which
    periods are still outstanding; `discount_cashflows` (flat yield) and
    `zspread.solve_zspread`/`price_with_zspread` (benchmark curve +
    spread) both build their own discounting on top of this, so neither
    can silently diverge from the other on *which* cash flows remain or
    *when* they fall relative to settlement.
    """
    with decimal.localcontext(DECIMAL_CONTEXT):
        if settlement_date < term_sheet.issue_date:
            raise ValueError(
                f"settlement_date ({settlement_date}) must be on or after "
                f"issue_date ({term_sheet.issue_date})"
            )
        _, _, day_count = resolve_conventions(term_sheet)
        schedule = schedule if schedule is not None else build_schedule(term_sheet)
        cashflows = build_cashflows(
            schedule, term_sheet.coupon_rate, term_sheet.frequency, day_count
        )
        current_index = _current_period_index(schedule, settlement_date)
        elapsed, full = _current_period_fractions(
            schedule.periods[current_index], settlement_date, term_sheet.frequency, day_count
        )
        fraction_remaining_in_current_period = Decimal(1) - elapsed / full

        results = []
        for offset, index in enumerate(range(current_index, len(schedule.periods))):
            period = schedule.periods[index]
            periods_from_settlement = fraction_remaining_in_current_period + Decimal(offset)
            period_context = DayCountContext(
                period.period_start_due, period.period_end_due, term_sheet.frequency
            )
            period_dcf = day_count.fraction(
                period.period_start_due, period.period_end_due, period_context
            )
            results.append(
                ScheduledCashflow(
                    period=period,
                    cashflow=cashflows[index],
                    period_day_count_fraction=period_dcf,
                    periods_from_settlement=periods_from_settlement,
                )
            )
        return tuple(results)


def discount_cashflows(
    term_sheet: TermSheet,
    settlement_date: date,
    yield_rate: Decimal,
    yield_convention: YieldConvention = YieldConvention.PERIODIC,
    schedule: Schedule | None = None,
) -> tuple[DiscountedCashflow, ...]:
    """The shared engine: every remaining cash flow, discounted to `settlement_date`.

    `price_from_yield` sums `present_value` over this; `explain_price`
    (explain.py) formats it line by line. Both read from here so they can
    never disagree.
    """
    with decimal.localcontext(DECIMAL_CONTEXT):
        scheduled = schedule_cashflows(term_sheet, settlement_date, schedule)
        frequency = Decimal(term_sheet.frequency)

        results = []
        for sc in scheduled:
            if yield_convention is YieldConvention.PERIODIC:
                discount_factor = (Decimal(1) + yield_rate / frequency) ** (
                    -sc.periods_from_settlement
                )
            else:
                discount_factor = (Decimal(1) + yield_rate) ** (
                    -(sc.periods_from_settlement / frequency)
                )
            present_value = sc.cashflow.total_amount * discount_factor
            results.append(
                DiscountedCashflow(
                    period=sc.period,
                    cashflow=sc.cashflow,
                    period_day_count_fraction=sc.period_day_count_fraction,
                    periods_from_settlement=sc.periods_from_settlement,
                    discount_factor=discount_factor,
                    present_value=present_value,
                )
            )
        return tuple(results)


def price_from_yield(
    term_sheet: TermSheet,
    settlement_date: date,
    yield_rate: Decimal,
    yield_convention: YieldConvention = YieldConvention.PERIODIC,
) -> PricingResult:
    with decimal.localcontext(DECIMAL_CONTEXT):
        schedule = build_schedule(term_sheet)
        discounted = discount_cashflows(
            term_sheet, settlement_date, yield_rate, yield_convention, schedule
        )
        dirty_price = sum((dc.present_value for dc in discounted), start=Decimal(0))
        accrued = accrued_interest(term_sheet, settlement_date, schedule)
        clean_price = dirty_price - accrued
        return PricingResult(
            clean_price=clean_price, dirty_price=dirty_price, accrued_interest=accrued
        )
