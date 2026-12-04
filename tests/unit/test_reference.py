import decimal
from datetime import date
from decimal import Decimal

import pytest

from bondengine import DECIMAL_CONTEXT
from bondengine.instruments.termsheet import TermSheet
from bondengine.pricing.reference import (
    YieldConvention,
    accrued_interest,
    price_from_yield,
)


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


def test_par_bond_prices_at_exactly_100_on_issue_date() -> None:
    # Classic bond-math identity: coupon rate == yield => clean price == par,
    # which only holds exactly if every regular coupon is the fixed amount
    # coupon_rate/frequency*100 (see cashflows.build_cashflows).
    bond = _bond()
    result = price_from_yield(
        bond,
        settlement_date=date(2024, 1, 15),
        yield_rate=Decimal("0.08"),
        yield_convention=YieldConvention.PERIODIC,
    )
    assert result.clean_price == Decimal(100)
    assert result.accrued_interest == Decimal(0)
    assert result.dirty_price == Decimal(100)


def test_par_bond_still_at_100_on_a_later_coupon_date() -> None:
    bond = _bond()
    result = price_from_yield(
        bond,
        settlement_date=date(2025, 1, 15),  # the 2nd coupon due date
        yield_rate=Decimal("0.08"),
        yield_convention=YieldConvention.PERIODIC,
    )
    assert result.clean_price == Decimal(100)
    assert result.accrued_interest == Decimal(0)


def test_accrued_interest_exact_half_period_under_act_act_icma() -> None:
    bond = _bond(
        issue_date=date(2024, 1, 1),
        maturity_date=date(2027, 1, 1),
        day_count="ACT_ACT_ICMA",
    )
    # 2024-01-01 -> 2024-07-01 is a 182-day period (2024 is leap); settling
    # 91 days in (2024-04-01) is exactly half of it.
    accrued = accrued_interest(bond, settlement_date=date(2024, 4, 1))
    assert accrued == Decimal(2)  # half of the 4.00 regular coupon


def test_dirty_equals_clean_plus_accrued_exactly() -> None:
    bond = _bond(issue_date=date(2024, 1, 1), maturity_date=date(2027, 1, 1))
    result = price_from_yield(
        bond,
        settlement_date=date(2024, 4, 1),
        yield_rate=Decimal("0.09"),
    )
    # Decimal arithmetic is context-sensitive: comparing these 34-digit
    # results outside the engine's own context would silently round them
    # under Python's default (28-digit) context first. See docs/AI_AUDIT.md.
    with decimal.localcontext(DECIMAL_CONTEXT):
        assert result.dirty_price - result.accrued_interest == result.clean_price


def test_zero_coupon_bond_matches_closed_form_discount_factor() -> None:
    bond = _bond(
        coupon_rate=Decimal(0),
        issue_date=date(2024, 1, 1),
        maturity_date=date(2026, 1, 1),
        frequency=2,
    )
    result = price_from_yield(
        bond,
        settlement_date=date(2024, 1, 1),
        yield_rate=Decimal("0.06"),
    )
    expected = Decimal(100) / (Decimal(1) + Decimal("0.06") / 2) ** 4
    assert abs(result.dirty_price - expected) < Decimal("1E-20")
    assert result.accrued_interest == Decimal(0)


def test_settlement_after_maturity_rejected() -> None:
    bond = _bond()
    with pytest.raises(ValueError, match="before.*maturity_date"):
        price_from_yield(bond, settlement_date=date(2028, 1, 1), yield_rate=Decimal("0.08"))


def test_settlement_equal_to_maturity_rejected() -> None:
    bond = _bond()
    with pytest.raises(ValueError, match="before.*maturity_date"):
        price_from_yield(bond, settlement_date=bond.maturity_date, yield_rate=Decimal("0.08"))


def test_settlement_before_issue_rejected() -> None:
    bond = _bond()
    with pytest.raises(ValueError, match="on or after"):
        price_from_yield(bond, settlement_date=date(2023, 1, 1), yield_rate=Decimal("0.08"))


def test_settlement_one_day_before_maturity() -> None:
    bond = _bond()
    result = price_from_yield(bond, settlement_date=date(2027, 1, 14), yield_rate=Decimal("0.08"))
    # Almost a full coupon has accrued (one day shy of the final coupon
    # date). ACT_ACT_INDIA accrues as coupon_rate * actual_days/365 (a
    # fixed basis), so for this specific 184-actual-day period (slightly
    # longer than the 182.5-day nominal half-year) accrued can slightly
    # *exceed* the regular coupon amount - a known, correct property of
    # fixed-basis day counts (confirmed against QuantLib, Phase 7), not a
    # bug. Bounded generously rather than by the regular coupon exactly.
    assert Decimal(0) < result.accrued_interest < Decimal("4.5")
    assert result.dirty_price > result.clean_price


def test_higher_yield_gives_lower_price_single_point_check() -> None:
    bond = _bond()
    low_yield_price = price_from_yield(
        bond, settlement_date=date(2024, 1, 15), yield_rate=Decimal("0.06")
    )
    high_yield_price = price_from_yield(
        bond, settlement_date=date(2024, 1, 15), yield_rate=Decimal("0.10")
    )
    assert high_yield_price.clean_price < low_yield_price.clean_price
