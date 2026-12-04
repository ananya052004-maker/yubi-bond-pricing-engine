from datetime import date

import pytest

from bondengine.calendars.calendar import HolidayCalendar, load_calendar

SAMPLE_DATA_DIR = "data/holidays"


def test_load_india_nse_merges_multiple_years() -> None:
    calendar = load_calendar("india_nse", SAMPLE_DATA_DIR)
    assert date(2024, 1, 26) in calendar.holidays
    assert date(2025, 1, 26) in calendar.holidays
    assert calendar.weekend == frozenset({5, 6})


def test_weekend_is_not_a_business_day() -> None:
    calendar = HolidayCalendar(name="test", weekend=frozenset({5, 6}), holidays=frozenset())
    assert not calendar.is_business_day(date(2024, 6, 1))  # Saturday
    assert not calendar.is_business_day(date(2024, 6, 2))  # Sunday
    assert calendar.is_business_day(date(2024, 6, 3))  # Monday


def test_holiday_on_a_weekday_is_not_a_business_day() -> None:
    calendar = HolidayCalendar(
        name="test", weekend=frozenset({5, 6}), holidays=frozenset({date(2024, 1, 26)})
    )
    assert calendar.is_holiday(date(2024, 1, 26))
    assert calendar.is_business_day(date(2024, 1, 25))


def test_load_unknown_calendar_raises() -> None:
    with pytest.raises(FileNotFoundError, match="no_such_calendar"):
        load_calendar("no_such_calendar", SAMPLE_DATA_DIR)
