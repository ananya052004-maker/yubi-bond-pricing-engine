from datetime import date

import pytest

from bondengine.calendars.calendar import HolidayCalendar, load_calendar
from bondengine.conventions.business_day import BUSINESS_DAY_REGISTRY
from bondengine.schedule.generator import generate_schedule, shift_months

UNADJUSTED = BUSINESS_DAY_REGISTRY.get("UNADJUSTED")
MODIFIED_FOLLOWING = BUSINESS_DAY_REGISTRY.get("MODIFIED_FOLLOWING")
NO_HOLIDAYS = HolidayCalendar(name="t", weekend=frozenset({5, 6}), holidays=frozenset())


def test_shift_months_clamps_to_month_end() -> None:
    assert shift_months(date(2024, 1, 31), 1) == date(2024, 2, 29)  # 2024 is leap
    assert shift_months(date(2023, 1, 31), 1) == date(2023, 2, 28)
    assert shift_months(date(2024, 3, 31), -1) == date(2024, 2, 29)


def test_shift_months_crosses_year_boundary() -> None:
    assert shift_months(date(2024, 1, 15), -6) == date(2023, 7, 15)
    assert shift_months(date(2023, 7, 15), 6) == date(2024, 1, 15)


def test_regular_semiannual_schedule_has_no_stubs() -> None:
    schedule = generate_schedule(
        issue_date=date(2024, 1, 15),
        maturity_date=date(2027, 1, 15),
        frequency=2,
        calendar=NO_HOLIDAYS,
        business_day_convention=UNADJUSTED,
    )
    assert schedule.due_dates == (
        date(2024, 7, 15),
        date(2025, 1, 15),
        date(2025, 7, 15),
        date(2026, 1, 15),
        date(2026, 7, 15),
        date(2027, 1, 15),
    )
    assert all(not p.is_stub for p in schedule.periods)
    assert schedule.periods[0].period_start_due == date(2024, 1, 15)
    assert schedule.periods[-1].period_end_due == date(2027, 1, 15)


def test_short_front_stub_is_the_default() -> None:
    schedule = generate_schedule(
        issue_date=date(2024, 2, 10),
        maturity_date=date(2027, 1, 15),
        frequency=2,
        calendar=NO_HOLIDAYS,
        business_day_convention=UNADJUSTED,
    )
    first = schedule.periods[0]
    assert first.period_start_due == date(2024, 2, 10)
    assert first.period_end_due == date(2024, 7, 15)
    assert first.is_stub
    assert len(schedule.periods) == 6
    assert all(not p.is_stub for p in schedule.periods[1:])


def test_long_front_stub_merges_first_two_periods() -> None:
    schedule = generate_schedule(
        issue_date=date(2024, 2, 10),
        maturity_date=date(2027, 1, 15),
        frequency=2,
        calendar=NO_HOLIDAYS,
        business_day_convention=UNADJUSTED,
        front_stub="long",
    )
    first = schedule.periods[0]
    assert first.period_start_due == date(2024, 2, 10)
    assert first.period_end_due == date(2025, 1, 15)
    assert first.is_stub
    assert len(schedule.periods) == 5


def test_explicit_first_coupon_date_matching_grid_has_no_stub() -> None:
    schedule = generate_schedule(
        issue_date=date(2024, 1, 10),
        maturity_date=date(2026, 1, 10),
        frequency=2,
        calendar=NO_HOLIDAYS,
        business_day_convention=UNADJUSTED,
        first_coupon_date=date(2024, 7, 10),
    )
    assert schedule.due_dates == (
        date(2024, 7, 10),
        date(2025, 1, 10),
        date(2025, 7, 10),
        date(2026, 1, 10),
    )
    assert all(not p.is_stub for p in schedule.periods)


def test_explicit_odd_first_coupon_date_flags_stub() -> None:
    schedule = generate_schedule(
        issue_date=date(2024, 1, 15),
        maturity_date=date(2027, 1, 15),
        frequency=2,
        calendar=NO_HOLIDAYS,
        business_day_convention=UNADJUSTED,
        first_coupon_date=date(2024, 8, 1),
    )
    assert schedule.due_dates[0] == date(2024, 8, 1)
    assert schedule.periods[0].is_stub  # issue -> first_coupon_date is ~6.5 months
    assert schedule.due_dates[1] == date(2025, 1, 15)  # rest of the grid is untouched


def test_month_end_leap_day_maturity_is_flagged_as_a_stub() -> None:
    # 31 Aug 2023 -> 6 months -> would be 29 Feb 2024 shifted forward, but
    # shifting 29 Feb 2024 back 6 months clamps to 29 Aug 2023, not 31 Aug:
    # the engine correctly refuses to call this "regular" rather than
    # silently mis-measuring the period.
    schedule = generate_schedule(
        issue_date=date(2023, 8, 31),
        maturity_date=date(2024, 2, 29),
        frequency=2,
        calendar=NO_HOLIDAYS,
        business_day_convention=UNADJUSTED,
    )
    assert schedule.due_dates == (date(2024, 2, 29),)
    assert schedule.periods[0].is_stub


def test_payment_date_is_adjusted_but_due_date_is_not() -> None:
    calendar = load_calendar("india_nse", "data/holidays")
    schedule = generate_schedule(
        issue_date=date(2023, 7, 26),
        maturity_date=date(2024, 7, 26),
        frequency=2,
        calendar=calendar,
        business_day_convention=MODIFIED_FOLLOWING,
    )
    first = schedule.periods[0]
    # 2024-01-26 (Republic Day, a Friday) is the unadjusted due date...
    assert first.period_end_due == date(2024, 1, 26)
    # ...but cash actually moves on the next business day, 2024-01-29.
    assert first.payment_date == date(2024, 1, 29)

    second = schedule.periods[1]
    assert second.period_end_due == date(2024, 7, 26)
    assert second.payment_date == date(2024, 7, 26)  # already a business day


def test_maturity_before_issue_rejected() -> None:
    with pytest.raises(ValueError, match="must be after issue_date"):
        generate_schedule(
            issue_date=date(2024, 1, 1),
            maturity_date=date(2023, 1, 1),
            frequency=2,
            calendar=NO_HOLIDAYS,
            business_day_convention=UNADJUSTED,
        )


def test_frequency_must_divide_twelve() -> None:
    with pytest.raises(ValueError, match="must evenly divide 12"):
        generate_schedule(
            issue_date=date(2024, 1, 1),
            maturity_date=date(2027, 1, 1),
            frequency=5,
            calendar=NO_HOLIDAYS,
            business_day_convention=UNADJUSTED,
        )


def test_first_coupon_date_before_issue_rejected() -> None:
    with pytest.raises(ValueError, match="first_coupon_date"):
        generate_schedule(
            issue_date=date(2024, 1, 1),
            maturity_date=date(2027, 1, 1),
            frequency=2,
            calendar=NO_HOLIDAYS,
            business_day_convention=UNADJUSTED,
            first_coupon_date=date(2023, 12, 1),
        )
