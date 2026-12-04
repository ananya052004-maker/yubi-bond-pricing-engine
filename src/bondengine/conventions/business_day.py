"""Business-day conventions: UNADJUSTED, FOLLOWING, MODIFIED_FOLLOWING, PRECEDING.

These roll a date that might land on a weekend/holiday onto an actual
trading day. The schedule generator (Phase 2) uses them to turn each
bond's unadjusted due date into the adjusted date cash actually moves on.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Protocol

from bondengine.calendars.calendar import HolidayCalendar
from bondengine.conventions.registry import Registry


class BusinessDayConvention(Protocol):
    def adjust(self, day: date, calendar: HolidayCalendar) -> date: ...


class Unadjusted:
    def adjust(self, day: date, calendar: HolidayCalendar) -> date:
        return day


class Following:
    def adjust(self, day: date, calendar: HolidayCalendar) -> date:
        result = day
        while not calendar.is_business_day(result):
            result += timedelta(days=1)
        return result


class Preceding:
    def adjust(self, day: date, calendar: HolidayCalendar) -> date:
        result = day
        while not calendar.is_business_day(result):
            result -= timedelta(days=1)
        return result


class ModifiedFollowing:
    def adjust(self, day: date, calendar: HolidayCalendar) -> date:
        following = Following().adjust(day, calendar)
        if following.month != day.month:
            return Preceding().adjust(day, calendar)
        return following


BUSINESS_DAY_REGISTRY: Registry[BusinessDayConvention] = Registry("business-day convention")
BUSINESS_DAY_REGISTRY.register("UNADJUSTED", Unadjusted())
BUSINESS_DAY_REGISTRY.register("FOLLOWING", Following())
BUSINESS_DAY_REGISTRY.register("MODIFIED_FOLLOWING", ModifiedFollowing())
BUSINESS_DAY_REGISTRY.register("PRECEDING", Preceding())
