from datetime import date
from decimal import Decimal

import pytest

from bondengine.instruments.termsheet import TermSheet
from bondengine.pricing.reference import price_from_yield
from bondengine.pricing.solver import SolverError
from bondengine.pricing.zspread import ZeroCurve, price_with_zspread, solve_zspread


def _bond(**overrides: object) -> TermSheet:
    defaults: dict[str, object] = {
        "face_value": Decimal(100),
        "coupon_rate": Decimal("0.08"),
        "frequency": 2,
        "issue_date": date(2024, 1, 15),
        "maturity_date": date(2027, 1, 15),
    }
    defaults.update(overrides)
    return TermSheet(**defaults)  # type: ignore[arg-type]


def test_zero_curve_requires_at_least_two_points() -> None:
    with pytest.raises(ValueError, match="at least 2 points"):
        ZeroCurve(points=((Decimal(5), Decimal("0.07")),))


def test_zero_curve_requires_sorted_tenors() -> None:
    with pytest.raises(ValueError, match="sorted"):
        ZeroCurve(points=((Decimal(5), Decimal("0.07")), (Decimal(1), Decimal("0.06"))))


def test_zero_curve_interpolates_linearly() -> None:
    curve = ZeroCurve(points=((Decimal(1), Decimal("0.06")), (Decimal(5), Decimal("0.10"))))
    assert curve.rate_at(Decimal(3)) == Decimal("0.08")  # exact midpoint


def test_zero_curve_holds_flat_beyond_the_ends() -> None:
    curve = ZeroCurve(points=((Decimal(1), Decimal("0.06")), (Decimal(5), Decimal("0.10"))))
    assert curve.rate_at(Decimal("0.1")) == Decimal("0.06")
    assert curve.rate_at(Decimal(20)) == Decimal("0.10")


def test_flat_curve_at_spread_zero_matches_flat_yield_pricing_exactly() -> None:
    bond = _bond()
    settlement = date(2024, 6, 1)
    flat_curve = ZeroCurve(points=((Decimal(0), Decimal("0.08")), (Decimal(30), Decimal("0.08"))))

    zspread_price = price_with_zspread(bond, settlement, flat_curve, Decimal(0))
    flat_yield_price = price_from_yield(bond, settlement, Decimal("0.08")).dirty_price

    assert abs(zspread_price - flat_yield_price) < Decimal("1E-20")


def test_solve_zspread_round_trips() -> None:
    bond = _bond()
    settlement = date(2024, 6, 1)
    curve = ZeroCurve(
        points=(
            (Decimal(1), Decimal("0.070")),
            (Decimal(3), Decimal("0.072")),
            (Decimal(5), Decimal("0.074")),
            (Decimal(10), Decimal("0.076")),
        )
    )
    injected_spread = Decimal("0.0150")
    target_price = price_with_zspread(bond, settlement, curve, injected_spread)

    solved_spread = solve_zspread(bond, settlement, curve, target_price)
    assert abs(solved_spread - injected_spread) < Decimal("1E-9")

    repriced = price_with_zspread(bond, settlement, curve, solved_spread)
    assert abs(repriced - target_price) < Decimal("1E-9")


def test_zspread_is_zero_when_price_matches_the_curve_exactly() -> None:
    bond = _bond()
    settlement = date(2024, 6, 1)
    curve = ZeroCurve(points=((Decimal(0), Decimal("0.09")), (Decimal(30), Decimal("0.09"))))
    curve_fair_price = price_with_zspread(bond, settlement, curve, Decimal(0))

    solved = solve_zspread(bond, settlement, curve, curve_fair_price)
    assert abs(solved) < Decimal("1E-9")


def test_price_strictly_decreases_as_zspread_increases() -> None:
    bond = _bond()
    settlement = date(2024, 6, 1)
    curve = ZeroCurve(points=((Decimal(1), Decimal("0.07")), (Decimal(10), Decimal("0.075"))))

    low = price_with_zspread(bond, settlement, curve, Decimal("0.01"))
    high = price_with_zspread(bond, settlement, curve, Decimal("0.03"))
    assert high < low


def test_upward_sloping_curve_gives_a_different_price_than_its_average_flat_yield() -> None:
    # A genuine check that the curve's shape matters, not just its level:
    # discounting off the sloped curve must differ from discounting off a
    # single flat rate equal to the curve's own average.
    bond = _bond()
    settlement = date(2024, 6, 1)
    sloped = ZeroCurve(points=((Decimal(1), Decimal("0.060")), (Decimal(3), Decimal("0.090"))))
    flat_at_average = ZeroCurve(
        points=((Decimal(0), Decimal("0.075")), (Decimal(30), Decimal("0.075")))
    )

    sloped_price = price_with_zspread(bond, settlement, sloped, Decimal(0))
    flat_price = price_with_zspread(bond, settlement, flat_at_average, Decimal(0))
    assert sloped_price != flat_price


def test_unreachable_target_raises_solver_error() -> None:
    bond = _bond()
    settlement = date(2024, 6, 1)
    curve = ZeroCurve(points=((Decimal(0), Decimal("0.08")), (Decimal(30), Decimal("0.08"))))
    with pytest.raises(SolverError):
        solve_zspread(bond, settlement, curve, Decimal(-5))
