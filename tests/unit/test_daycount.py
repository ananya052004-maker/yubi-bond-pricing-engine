from datetime import date
from decimal import Decimal

import pytest

from bondengine.conventions.daycount import (
    DAYCOUNT_REGISTRY,
    DayCountContext,
)


def test_actual_365_fixed() -> None:
    dc = DAYCOUNT_REGISTRY.get("ACT_365F")
    assert dc.fraction(date(2023, 1, 1), date(2023, 1, 11)) == Decimal(10) / Decimal(365)


def test_actual_360() -> None:
    dc = DAYCOUNT_REGISTRY.get("ACT_360")
    # 2024 is a leap year: Jan(31) + Feb(29) + Mar(31) = 91 actual days.
    assert dc.fraction(date(2024, 1, 1), date(2024, 4, 1)) == Decimal(91) / Decimal(360)


def test_thirty_360_simple_month() -> None:
    dc = DAYCOUNT_REGISTRY.get("THIRTY_360")
    assert dc.fraction(date(2024, 1, 15), date(2024, 2, 15)) == Decimal(30) / Decimal(360)


def test_thirty_360_day_31_clamping() -> None:
    dc = DAYCOUNT_REGISTRY.get("THIRTY_360")
    # Both end-of-month 31sts collapse to 30, giving exactly 2 "30-day months".
    assert dc.fraction(date(2024, 1, 31), date(2024, 3, 31)) == Decimal(60) / Decimal(360)


def test_actual_actual_icma_quarter_of_semiannual_period() -> None:
    dc = DAYCOUNT_REGISTRY.get("ACT_ACT_ICMA")
    context = DayCountContext(
        period_start=date(2024, 1, 1), period_end=date(2024, 7, 1), frequency=2
    )
    fraction = dc.fraction(date(2024, 1, 1), date(2024, 4, 1), context)
    assert fraction == Decimal("0.25")


def test_actual_actual_icma_requires_context() -> None:
    dc = DAYCOUNT_REGISTRY.get("ACT_ACT_ICMA")
    with pytest.raises(ValueError, match="requires a DayCountContext"):
        dc.fraction(date(2024, 1, 1), date(2024, 4, 1))


def test_actual_actual_india_leap_year_period() -> None:
    dc = DAYCOUNT_REGISTRY.get("ACT_ACT_INDIA")
    # Feb 2024 has 29 days and falls inside [2024-02-01, 2024-03-01).
    assert dc.fraction(date(2024, 2, 1), date(2024, 3, 1)) == Decimal(29) / Decimal(366)


def test_actual_actual_india_non_leap_year_period() -> None:
    dc = DAYCOUNT_REGISTRY.get("ACT_ACT_INDIA")
    assert dc.fraction(date(2023, 2, 1), date(2023, 3, 1)) == Decimal(28) / Decimal(365)


def test_actual_actual_india_period_without_feb_29_in_leap_year() -> None:
    dc = DAYCOUNT_REGISTRY.get("ACT_ACT_INDIA")
    # 2024 is a leap year, but this period (Mar-Jun) never touches Feb 29.
    assert dc.fraction(date(2024, 3, 1), date(2024, 6, 1)) == Decimal(92) / Decimal(365)


def test_registry_lists_all_five_conventions() -> None:
    assert DAYCOUNT_REGISTRY.names() == [
        "ACT_360",
        "ACT_365F",
        "ACT_ACT_ICMA",
        "ACT_ACT_INDIA",
        "THIRTY_360",
    ]
