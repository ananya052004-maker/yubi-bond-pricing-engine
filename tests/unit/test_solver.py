from datetime import date
from decimal import Decimal

import pytest

from bondengine.instruments.termsheet import TermSheet
from bondengine.pricing.reference import YieldConvention, price_from_yield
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


def test_round_trip_price_to_yield_to_price() -> None:
    bond = _bond()
    settlement = date(2024, 6, 1)
    original_yield = Decimal("0.0925")
    priced = price_from_yield(bond, settlement, original_yield)

    solved = yield_from_price(bond, settlement, priced.clean_price, price_type="clean")
    assert abs(solved.yield_rate - original_yield) < Decimal("1E-10")

    repriced = price_from_yield(bond, settlement, solved.yield_rate)
    assert abs(repriced.clean_price - priced.clean_price) < Decimal("1E-10")


def test_par_price_solves_back_to_coupon_rate() -> None:
    bond = _bond()
    solved = yield_from_price(
        bond, settlement_date=date(2024, 1, 15), target_price=Decimal(100), price_type="clean"
    )
    assert abs(solved.yield_rate - Decimal("0.08")) < Decimal("1E-10")


def test_solver_handles_very_high_yield() -> None:
    bond = _bond()
    settlement = date(2024, 6, 1)
    original_yield = Decimal("2.00")  # 200%, an explicit brief edge case
    priced = price_from_yield(bond, settlement, original_yield)
    solved = yield_from_price(bond, settlement, priced.clean_price, price_type="clean")
    assert abs(solved.yield_rate - original_yield) < Decimal("1E-8")


def test_solver_handles_negative_yield() -> None:
    bond = _bond()
    settlement = date(2024, 6, 1)
    original_yield = Decimal("-0.01")
    priced = price_from_yield(bond, settlement, original_yield)
    solved = yield_from_price(bond, settlement, priced.clean_price, price_type="clean")
    assert abs(solved.yield_rate - original_yield) < Decimal("1E-10")


def test_solver_dirty_price_type() -> None:
    bond = _bond()
    settlement = date(2024, 6, 1)
    original_yield = Decimal("0.07")
    priced = price_from_yield(bond, settlement, original_yield)
    solved = yield_from_price(bond, settlement, priced.dirty_price, price_type="dirty")
    assert abs(solved.yield_rate - original_yield) < Decimal("1E-10")


def test_solver_works_for_annual_effective_convention() -> None:
    bond = _bond()
    settlement = date(2024, 6, 1)
    original_yield = Decimal("0.085")
    priced = price_from_yield(
        bond, settlement, original_yield, yield_convention=YieldConvention.ANNUAL_EFFECTIVE
    )
    solved = yield_from_price(
        bond,
        settlement,
        priced.clean_price,
        price_type="clean",
        yield_convention=YieldConvention.ANNUAL_EFFECTIVE,
    )
    assert abs(solved.yield_rate - original_yield) < Decimal("1E-10")


def test_unreachably_low_price_raises_solver_error() -> None:
    bond = _bond()
    with pytest.raises(SolverError, match="unreachably"):
        yield_from_price(
            bond, settlement_date=date(2024, 6, 1), target_price=Decimal("-5"), price_type="dirty"
        )
