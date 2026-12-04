"""External parity against QuantLib, on plain (option-free, bullet,
non-stub) fixed-rate bonds, with explicitly matching conventions.

See tests/parity/quantlib_helpers.py for why ACT_ACT_ICMA gets full
price parity while the other conventions get accrued-interest-only
parity - it's a genuine, documented difference in how discounting
relates to day count (docs/DECISIONS.md, Phase 7), not a bug.
"""

from datetime import date
from decimal import Decimal

import pytest

from bondengine.instruments.termsheet import TermSheet
from bondengine.pricing.reference import accrued_interest, price_from_yield

from .quantlib_helpers import accrued_with_quantlib_fixed_basis, price_with_quantlib_act_act_icma

PRICE_TOLERANCE = 1e-6
ACCRUED_TOLERANCE = 1e-6

PLAIN_BONDS = [
    # (issue, maturity, frequency, coupon_rate)
    (date(2024, 1, 15), date(2027, 1, 15), 2, Decimal("0.08")),
    (date(2022, 6, 1), date(2032, 6, 1), 2, Decimal("0.065")),
    (date(2023, 3, 1), date(2026, 3, 1), 4, Decimal("0.10")),
    (date(2020, 1, 1), date(2025, 1, 1), 1, Decimal("0.05")),
    (date(2024, 2, 1), date(2029, 2, 1), 12, Decimal("0.075")),
]

SETTLEMENTS_AND_YIELDS = [
    (date(2024, 6, 1), Decimal("0.09")),
    (date(2025, 3, 15), Decimal("0.07")),
    (date(2026, 11, 1), Decimal("0.12")),
]


def _bond(
    issue: date, maturity: date, frequency: int, coupon_rate: Decimal, day_count: str
) -> TermSheet:
    return TermSheet(
        face_value=Decimal(100),
        coupon_rate=coupon_rate,
        frequency=frequency,
        issue_date=issue,
        maturity_date=maturity,
        day_count=day_count,
        business_day_convention="UNADJUSTED",
    )


def _valid_settlements(issue: date, maturity: date) -> list[tuple[date, Decimal]]:
    return [(s, y) for s, y in SETTLEMENTS_AND_YIELDS if issue <= s < maturity]


@pytest.mark.parametrize(("issue", "maturity", "frequency", "coupon_rate"), PLAIN_BONDS)
def test_full_price_matches_quantlib_for_act_act_icma(
    issue: date, maturity: date, frequency: int, coupon_rate: Decimal
) -> None:
    bond = _bond(issue, maturity, frequency, coupon_rate, "ACT_ACT_ICMA")
    for settlement, yield_rate in _valid_settlements(issue, maturity):
        ours = price_from_yield(bond, settlement, yield_rate)
        theirs = price_with_quantlib_act_act_icma(
            issue, maturity, frequency, coupon_rate, settlement, yield_rate
        )
        assert abs(float(ours.clean_price) - theirs.clean_price) < PRICE_TOLERANCE
        assert abs(float(ours.dirty_price) - theirs.dirty_price) < PRICE_TOLERANCE
        assert abs(float(ours.accrued_interest) - theirs.accrued_interest) < ACCRUED_TOLERANCE


@pytest.mark.parametrize(("issue", "maturity", "frequency", "coupon_rate"), PLAIN_BONDS)
@pytest.mark.parametrize("day_count", ["ACT_365F", "ACT_360", "THIRTY_360"])
def test_accrued_interest_matches_quantlib_for_fixed_basis_day_counts(
    issue: date, maturity: date, frequency: int, coupon_rate: Decimal, day_count: str
) -> None:
    bond = _bond(issue, maturity, frequency, coupon_rate, day_count)
    for settlement, _ in _valid_settlements(issue, maturity):
        ours = accrued_interest(bond, settlement)
        theirs = accrued_with_quantlib_fixed_basis(
            issue, maturity, frequency, coupon_rate, settlement, day_count
        )
        assert abs(float(ours) - theirs) < ACCRUED_TOLERANCE
