from datetime import date
from decimal import Decimal

from bondengine.calendars.calendar import HolidayCalendar
from bondengine.conventions.business_day import BUSINESS_DAY_REGISTRY
from bondengine.conventions.daycount import DAYCOUNT_REGISTRY, DayCountContext
from bondengine.pricing.cashflows import build_cashflows
from bondengine.schedule.generator import generate_schedule

NO_HOLIDAYS = HolidayCalendar(name="t", weekend=frozenset({5, 6}), holidays=frozenset())
UNADJUSTED = BUSINESS_DAY_REGISTRY.get("UNADJUSTED")


def test_regular_periods_get_fixed_equal_coupons() -> None:
    schedule = generate_schedule(
        issue_date=date(2024, 1, 15),
        maturity_date=date(2027, 1, 15),
        frequency=2,
        calendar=NO_HOLIDAYS,
        business_day_convention=UNADJUSTED,
    )
    day_count = DAYCOUNT_REGISTRY.get("ACT_ACT_INDIA")
    cashflows = build_cashflows(schedule, Decimal("0.08"), 2, day_count)
    assert len(cashflows) == 6
    for cf in cashflows[:-1]:
        assert cf.coupon_amount == Decimal(4)
        assert cf.principal_amount == Decimal(0)
    assert cashflows[-1].coupon_amount == Decimal(4)
    assert cashflows[-1].principal_amount == Decimal(100)
    assert cashflows[-1].total_amount == Decimal(104)


def test_zero_coupon_bond_has_no_interim_cashflow() -> None:
    schedule = generate_schedule(
        issue_date=date(2024, 1, 15),
        maturity_date=date(2027, 1, 15),
        frequency=2,
        calendar=NO_HOLIDAYS,
        business_day_convention=UNADJUSTED,
    )
    day_count = DAYCOUNT_REGISTRY.get("ACT_ACT_INDIA")
    cashflows = build_cashflows(schedule, Decimal(0), 2, day_count)
    for cf in cashflows[:-1]:
        assert cf.total_amount == Decimal(0)
    assert cashflows[-1].total_amount == Decimal(100)


def test_stub_coupon_is_prorated_by_day_count() -> None:
    schedule = generate_schedule(
        issue_date=date(2024, 2, 10),
        maturity_date=date(2027, 1, 15),
        frequency=2,
        calendar=NO_HOLIDAYS,
        business_day_convention=UNADJUSTED,
    )
    assert schedule.periods[0].is_stub
    # ACT_ACT_ICMA would not show the difference: its fraction() applied to a
    # period's own bounds is always exactly 1/frequency by construction,
    # regardless of actual length. ACT_365F's fraction genuinely depends on
    # the period's actual day count, so it exposes the proration.
    day_count = DAYCOUNT_REGISTRY.get("ACT_365F")
    cashflows = build_cashflows(schedule, Decimal("0.08"), 2, day_count)

    first = schedule.periods[0]
    context = DayCountContext(first.period_start_due, first.period_end_due, 2)
    expected_fraction = day_count.fraction(first.period_start_due, first.period_end_due, context)
    assert cashflows[0].coupon_amount == Decimal("0.08") * expected_fraction * Decimal(100)
    assert cashflows[0].coupon_amount != Decimal(4)  # stub differs from the regular coupon
