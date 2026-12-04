from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from bondengine.instruments.termsheet import TermSheet


def _bond(**overrides: object) -> TermSheet:
    defaults: dict[str, object] = {
        "face_value": Decimal(100),
        "coupon_rate": Decimal("0.075"),
        "frequency": 2,
        "issue_date": date(2024, 1, 15),
        "maturity_date": date(2027, 1, 15),
    }
    defaults.update(overrides)
    return TermSheet(**defaults)  # type: ignore[arg-type]


def test_valid_term_sheet_has_expected_defaults() -> None:
    bond = _bond()
    assert bond.day_count == "ACT_ACT_INDIA"
    assert bond.business_day_convention == "MODIFIED_FOLLOWING"
    assert bond.front_stub == "short"


def test_zero_coupon_is_allowed() -> None:
    bond = _bond(coupon_rate=Decimal(0))
    assert bond.coupon_rate == 0


def test_term_sheet_is_frozen() -> None:
    bond = _bond()
    with pytest.raises(ValidationError):
        bond.coupon_rate = Decimal("0.08")  # type: ignore[misc]


def test_maturity_before_issue_rejected() -> None:
    with pytest.raises(ValidationError, match="must be after issue_date"):
        _bond(issue_date=date(2027, 1, 15), maturity_date=date(2024, 1, 15))


def test_negative_coupon_rejected() -> None:
    with pytest.raises(ValidationError):
        _bond(coupon_rate=Decimal("-0.01"))


def test_non_positive_face_value_rejected() -> None:
    with pytest.raises(ValidationError):
        _bond(face_value=Decimal(0))


def test_frequency_must_divide_twelve() -> None:
    with pytest.raises(ValidationError, match="must evenly divide 12"):
        _bond(frequency=5)


def test_unknown_day_count_rejected() -> None:
    with pytest.raises(ValidationError, match="unknown day_count"):
        _bond(day_count="NOT_A_CONVENTION")


def test_unknown_business_day_convention_rejected() -> None:
    with pytest.raises(ValidationError, match="unknown business_day_convention"):
        _bond(business_day_convention="NOT_A_CONVENTION")


def test_first_coupon_date_outside_issue_maturity_rejected() -> None:
    with pytest.raises(ValidationError, match="first_coupon_date"):
        _bond(first_coupon_date=date(2023, 1, 1))
