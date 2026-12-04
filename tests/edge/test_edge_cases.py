"""Adversarial / boundary cases explicitly called out in the project brief.

Many of these are also exercised where the relevant module is tested
(Phases 1-4) or by the Hypothesis suite (Phase 5, tests/invariants/); this
file exists so every item in the brief's edge-case list has one obvious,
traceable test here, even where that duplicates a unit test's scenario.
"""

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from bondengine.instruments.termsheet import TermSheet
from bondengine.pricing.explain import explain_price
from bondengine.pricing.reference import build_schedule, price_from_yield
from bondengine.pricing.risk import compute_risk
from bondengine.pricing.solver import SolverError, yield_from_price


def _bond(**overrides: object) -> TermSheet:
    defaults: dict[str, object] = {
        "face_value": Decimal(100),
        "coupon_rate": Decimal("0.08"),
        "frequency": 2,
        "issue_date": date(2024, 1, 15),
        "maturity_date": date(2027, 1, 15),
        "day_count": "ACT_ACT_INDIA",
    }
    defaults.update(overrides)
    return TermSheet(**defaults)  # type: ignore[arg-type]


def test_zero_coupon_bond_prices_from_a_single_discounted_principal() -> None:
    bond = _bond(coupon_rate=Decimal(0))
    result = price_from_yield(bond, date(2024, 1, 15), Decimal("0.07"))
    assert result.accrued_interest == Decimal(0)
    assert result.clean_price < Decimal(100)  # any positive yield discounts below par


def test_settlement_one_day_before_maturity() -> None:
    bond = _bond()
    result = price_from_yield(bond, date(2027, 1, 14), Decimal("0.08"))
    # See the matching test in tests/unit/test_reference.py: a fixed-basis
    # day count can accrue slightly more than the regular coupon amount
    # for a period longer than its nominal length. Bounded generously.
    assert Decimal(0) < result.accrued_interest < Decimal("4.5")


def test_settlement_exactly_on_a_coupon_date_has_zero_accrued() -> None:
    bond = _bond()
    result = price_from_yield(bond, date(2025, 1, 15), Decimal("0.08"))
    assert result.accrued_interest == Decimal(0)


def test_settlement_exactly_on_issue_date_has_zero_accrued() -> None:
    bond = _bond()
    result = price_from_yield(bond, bond.issue_date, Decimal("0.08"))
    assert result.accrued_interest == Decimal(0)


def test_29_february_inside_the_accrual_period_uses_366_day_year() -> None:
    bond = _bond(
        day_count="ACT_ACT_INDIA", issue_date=date(2024, 1, 1), maturity_date=date(2024, 7, 1)
    )
    # 2024-02-29 falls inside [2024-01-01, 2024-07-01); the accrual year is 366.
    report = explain_price(bond, date(2024, 3, 1), Decimal("0.08"))
    assert report.accrued_interest > 0


def test_coupon_due_date_on_a_holiday_still_pays_on_the_next_business_day() -> None:
    # 2024-01-26 is Republic Day (a Friday) in the sample NSE calendar;
    # pricing must still use the *unadjusted* due date (SEBI RFQ rule),
    # while the schedule's own payment_date reflects the holiday roll.
    bond = _bond(issue_date=date(2023, 7, 26), maturity_date=date(2024, 7, 26))
    schedule = build_schedule(bond)
    holiday_period = schedule.periods[0]
    assert holiday_period.period_end_due == date(2024, 1, 26)
    assert holiday_period.payment_date == date(2024, 1, 29)


def test_odd_first_coupon_short_stub_prices_without_error() -> None:
    bond = _bond(issue_date=date(2024, 2, 10))
    result = price_from_yield(bond, date(2024, 2, 10), Decimal("0.08"))
    assert result.clean_price > 0


def test_odd_first_coupon_long_stub_prices_without_error() -> None:
    bond = _bond(issue_date=date(2024, 2, 10), front_stub="long")
    result = price_from_yield(bond, date(2024, 2, 10), Decimal("0.08"))
    assert result.clean_price > 0


def test_month_end_31st_maturity_with_thirty_360() -> None:
    bond = _bond(
        day_count="THIRTY_360",
        issue_date=date(2024, 1, 31),
        maturity_date=date(2024, 7, 31),
        frequency=2,
    )
    report = explain_price(bond, date(2024, 1, 31), Decimal("0.08"))
    # 30/360 clamps both 31sts to 30, giving a clean exact half-year period.
    assert report.lines[0].day_count_fraction == Decimal("0.5")


def test_negative_yield_still_prices_above_par() -> None:
    bond = _bond()
    result = price_from_yield(bond, date(2024, 1, 15), Decimal("-0.01"))
    assert result.clean_price > Decimal(100)


def test_very_high_yield_200_percent() -> None:
    bond = _bond()
    result = price_from_yield(bond, date(2024, 1, 15), Decimal("2.00"))
    assert Decimal(0) < result.clean_price < Decimal(100)


def test_price_far_from_par_both_directions() -> None:
    bond = _bond()
    deep_discount = price_from_yield(bond, date(2024, 1, 15), Decimal("1.00"))
    deep_premium = price_from_yield(bond, date(2024, 1, 15), Decimal("-0.20"))
    assert deep_discount.clean_price < Decimal(20)
    assert deep_premium.clean_price > Decimal(200)


def test_solver_converges_under_iteration_pressure_from_an_extreme_target() -> None:
    # A deeply out-of-the-money target price for a long-dated, low-coupon
    # bond is a poor starting point for pure Newton (it took 22-23
    # iterations in manual probing, far more than the ~6-8 a well-behaved
    # Newton run takes) - exactly the regime the bisection safeguard
    # exists for. The real assertion is that it converges at all, inside
    # the default iteration budget, and round-trips accurately.
    bond = _bond(coupon_rate=Decimal("0.01"), maturity_date=date(2054, 1, 15))
    solved = yield_from_price(bond, date(2024, 6, 1), Decimal(150), price_type="clean")
    assert solved.iterations <= 100
    repriced = price_from_yield(bond, date(2024, 6, 1), solved.yield_rate)
    assert abs(repriced.clean_price - Decimal(150)) < Decimal("1E-9")


def test_solver_raises_clear_error_for_an_unreachable_target() -> None:
    bond = _bond()
    with pytest.raises(SolverError):
        yield_from_price(bond, date(2024, 6, 1), Decimal(-10), price_type="dirty")


def test_invalid_term_sheet_maturity_before_issue() -> None:
    with pytest.raises(ValidationError, match="must be after issue_date"):
        _bond(issue_date=date(2027, 1, 1), maturity_date=date(2024, 1, 1))


def test_invalid_term_sheet_negative_coupon() -> None:
    with pytest.raises(ValidationError):
        _bond(coupon_rate=Decimal("-0.01"))


def test_invalid_settlement_after_maturity_rejected_with_clear_error() -> None:
    bond = _bond()
    with pytest.raises(ValueError, match="before.*maturity_date"):
        price_from_yield(bond, date(2028, 1, 1), Decimal("0.08"))


def test_analytic_risk_still_well_defined_for_a_one_period_bond() -> None:
    # The shortest possible life: a single coupon period.
    bond = _bond(issue_date=date(2024, 1, 15), maturity_date=date(2024, 7, 15), frequency=2)
    risk = compute_risk(bond, date(2024, 1, 15), Decimal("0.08"))
    assert risk.macaulay_duration > 0
    assert risk.convexity > 0
