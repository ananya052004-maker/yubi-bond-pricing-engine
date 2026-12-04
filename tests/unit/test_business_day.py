from datetime import date

from bondengine.calendars.calendar import HolidayCalendar
from bondengine.conventions.business_day import BUSINESS_DAY_REGISTRY

WEEKEND = frozenset({5, 6})  # Saturday, Sunday


def test_unadjusted_never_moves() -> None:
    adjust = BUSINESS_DAY_REGISTRY.get("UNADJUSTED").adjust
    calendar = HolidayCalendar(name="t", weekend=WEEKEND, holidays=frozenset({date(2024, 1, 26)}))
    assert adjust(date(2024, 1, 26), calendar) == date(2024, 1, 26)


def test_following_rolls_forward_over_holiday_and_weekend() -> None:
    # 2024-01-26 (Fri, Republic Day) -> 27 Sat, 28 Sun -> next business day is 29 Mon.
    calendar = HolidayCalendar(name="t", weekend=WEEKEND, holidays=frozenset({date(2024, 1, 26)}))
    adjust = BUSINESS_DAY_REGISTRY.get("FOLLOWING").adjust
    assert adjust(date(2024, 1, 26), calendar) == date(2024, 1, 29)


def test_preceding_rolls_backward_over_holiday() -> None:
    # 2024-01-26 is a Friday holiday; the prior business day is Thursday 25th.
    calendar = HolidayCalendar(name="t", weekend=WEEKEND, holidays=frozenset({date(2024, 1, 26)}))
    adjust = BUSINESS_DAY_REGISTRY.get("PRECEDING").adjust
    assert adjust(date(2024, 1, 26), calendar) == date(2024, 1, 25)


def test_modified_following_falls_back_when_following_crosses_month() -> None:
    # 2024-05-31 is a Friday; Following would roll to 2024-06-03 (a new
    # month), so Modified Following instead rolls backward to 2024-05-30.
    calendar = HolidayCalendar(name="t", weekend=WEEKEND, holidays=frozenset({date(2024, 5, 31)}))
    adjust = BUSINESS_DAY_REGISTRY.get("MODIFIED_FOLLOWING").adjust
    assert adjust(date(2024, 5, 31), calendar) == date(2024, 5, 30)


def test_modified_following_matches_following_when_same_month() -> None:
    # 2024-01-26 (Fri) rolling to Monday 29th stays within January.
    calendar = HolidayCalendar(name="t", weekend=WEEKEND, holidays=frozenset({date(2024, 1, 26)}))
    adjust = BUSINESS_DAY_REGISTRY.get("MODIFIED_FOLLOWING").adjust
    assert adjust(date(2024, 1, 26), calendar) == date(2024, 1, 29)


def test_business_day_is_left_unchanged_by_every_convention() -> None:
    calendar = HolidayCalendar(name="t", weekend=WEEKEND, holidays=frozenset())
    monday = date(2024, 1, 29)
    for name in BUSINESS_DAY_REGISTRY.names():
        assert BUSINESS_DAY_REGISTRY.get(name).adjust(monday, calendar) == monday
