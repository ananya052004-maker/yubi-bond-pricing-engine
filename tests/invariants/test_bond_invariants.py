"""Property-based invariants, checked across many random-but-valid bonds.

Every invariant here is one the brief lists as something the engine must
prove automatically, not just demonstrate on hand-picked examples.
"""

import decimal
from datetime import date
from decimal import Decimal

from hypothesis import given

from bondengine import DECIMAL_CONTEXT
from bondengine.conventions.daycount import actual_actual_isda_years
from bondengine.instruments.termsheet import TermSheet
from bondengine.pricing.explain import explain_price
from bondengine.pricing.reference import (
    YieldConvention,
    accrued_interest,
    build_schedule,
    price_from_yield,
)
from bondengine.pricing.risk import compute_risk, modified_duration_bump
from bondengine.pricing.solver import yield_from_price
from bondengine.pricing.zspread import ZeroCurve, price_with_zspread, solve_zspread

from .strategies import general_bond_and_settlement, general_bonds, regular_bonds, yield_rates

BondAndSettlement = tuple[TermSheet, date]


@given(bond_and_settlement=general_bond_and_settlement(), yield_rate=yield_rates())
def test_round_trip_price_yield_price(
    bond_and_settlement: BondAndSettlement, yield_rate: Decimal
) -> None:
    bond, settlement = bond_and_settlement
    first = price_from_yield(bond, settlement, yield_rate)
    solved = yield_from_price(bond, settlement, first.clean_price, price_type="clean")
    second = price_from_yield(bond, settlement, solved.yield_rate)
    with decimal.localcontext(DECIMAL_CONTEXT):
        assert abs(first.clean_price - second.clean_price) < Decimal("1E-10")


@given(
    bond_and_settlement=general_bond_and_settlement(),
    yield_rate=yield_rates(),
    bump=yield_rates(),
)
def test_price_strictly_decreases_as_yield_increases(
    bond_and_settlement: BondAndSettlement, yield_rate: Decimal, bump: Decimal
) -> None:
    bond, settlement = bond_and_settlement
    if bump <= 0:
        bump = -bump + Decimal("0.0001")
    low = price_from_yield(bond, settlement, yield_rate)
    high = price_from_yield(bond, settlement, yield_rate + bump)
    assert high.dirty_price < low.dirty_price


@given(bond_and_settlement=general_bond_and_settlement(), yield_rate=yield_rates())
def test_dirty_equals_clean_plus_accrued_exactly(
    bond_and_settlement: BondAndSettlement, yield_rate: Decimal
) -> None:
    bond, settlement = bond_and_settlement
    result = price_from_yield(bond, settlement, yield_rate)
    with decimal.localcontext(DECIMAL_CONTEXT):
        assert result.dirty_price - result.accrued_interest == result.clean_price


@given(bond_and_settlement=general_bond_and_settlement(), yield_rate=yield_rates())
def test_sum_of_cashflow_pvs_equals_dirty_price_exactly(
    bond_and_settlement: BondAndSettlement, yield_rate: Decimal
) -> None:
    bond, settlement = bond_and_settlement
    report = explain_price(bond, settlement, yield_rate)
    with decimal.localcontext(DECIMAL_CONTEXT):
        total_pv = sum((line.present_value for line in report.lines), start=Decimal(0))
        assert total_pv == report.dirty_price


@given(bond=regular_bonds())
def test_par_bond_prices_at_exactly_100_on_any_coupon_date(bond: TermSheet) -> None:
    # Only meaningful on a coupon date of a stub-free bond (see
    # docs/DECISIONS.md, Phase 3: a front stub's prorated coupon breaks
    # this identity if it's still among the remaining cash flows).
    due_dates = build_schedule(bond).due_dates
    settlement_candidates = [bond.issue_date, *due_dates[:-1]]
    for settlement in settlement_candidates:
        result = price_from_yield(bond, settlement, bond.coupon_rate)
        # Decimal's ** still rounds to the context's 34 significant digits
        # even for an exact integer exponent, since the mathematically
        # exact result of (1+y)^-n rarely has a finite decimal expansion.
        # A ~1E-33 residual is that rounding noise, not a pricing error.
        assert abs(result.clean_price - Decimal(100)) < Decimal("1E-28")
        assert result.accrued_interest == Decimal(0)


@given(bond_and_settlement=general_bond_and_settlement(), yield_rate=yield_rates())
def test_accrued_interest_bounds(
    bond_and_settlement: BondAndSettlement, yield_rate: Decimal
) -> None:
    bond, settlement = bond_and_settlement
    result = price_from_yield(bond, settlement, yield_rate)
    assert result.accrued_interest >= 0
    regular_coupon = bond.coupon_rate / Decimal(bond.frequency) * Decimal(100)
    # A stub coupon can exceed the regular one (a "long stub"), so allow
    # generous headroom rather than asserting against the regular amount
    # alone.
    assert result.accrued_interest < regular_coupon * 3 + Decimal(1)


@given(bond=general_bonds())
def test_accrued_interest_is_zero_on_issue_date(bond: TermSheet) -> None:
    assert accrued_interest(bond, bond.issue_date) == Decimal(0)


@given(bond_and_settlement=general_bond_and_settlement(), yield_rate=yield_rates())
def test_convexity_is_positive(bond_and_settlement: BondAndSettlement, yield_rate: Decimal) -> None:
    bond, settlement = bond_and_settlement
    risk = compute_risk(bond, settlement, yield_rate)
    assert risk.convexity > 0


@given(bond_and_settlement=general_bond_and_settlement(), yield_rate=yield_rates())
def test_macaulay_duration_never_exceeds_time_to_maturity(
    bond_and_settlement: BondAndSettlement, yield_rate: Decimal
) -> None:
    bond, settlement = bond_and_settlement
    risk = compute_risk(bond, settlement, yield_rate)
    with decimal.localcontext(DECIMAL_CONTEXT):
        years_to_maturity = Decimal((bond.maturity_date - settlement).days) / Decimal(365)
        assert risk.macaulay_duration <= years_to_maturity


@given(bond_and_settlement=general_bond_and_settlement(), yield_rate=yield_rates())
def test_zero_coupon_macaulay_duration_equals_time_to_maturity(
    bond_and_settlement: BondAndSettlement, yield_rate: Decimal
) -> None:
    bond, settlement = bond_and_settlement
    zero_coupon = bond.model_copy(update={"coupon_rate": Decimal(0)})
    risk = compute_risk(zero_coupon, settlement, yield_rate)
    years_to_maturity = actual_actual_isda_years(settlement, zero_coupon.maturity_date)
    assert abs(risk.macaulay_duration - years_to_maturity) < Decimal("1E-18")


@given(bond_and_settlement=general_bond_and_settlement(), yield_rate=yield_rates())
def test_analytic_duration_agrees_with_bump_and_reprice(
    bond_and_settlement: BondAndSettlement, yield_rate: Decimal
) -> None:
    bond, settlement = bond_and_settlement
    risk = compute_risk(bond, settlement, yield_rate)
    bumped = modified_duration_bump(bond, settlement, yield_rate, bump=Decimal("1E-6"))
    assert abs(risk.modified_duration - bumped) < Decimal("1E-6")


@given(bond_and_settlement=general_bond_and_settlement(), yield_rate=yield_rates())
def test_pv01_matches_bump_and_reprice(
    bond_and_settlement: BondAndSettlement, yield_rate: Decimal
) -> None:
    bond, settlement = bond_and_settlement
    risk = compute_risk(bond, settlement, yield_rate)
    now = price_from_yield(bond, settlement, yield_rate).dirty_price
    bumped = price_from_yield(bond, settlement, yield_rate + Decimal("0.0001")).dirty_price
    with decimal.localcontext(DECIMAL_CONTEXT):
        assert risk.pv01 == now - bumped


@given(bond_and_settlement=general_bond_and_settlement(), yield_rate=yield_rates())
def test_determinism_same_input_same_output(
    bond_and_settlement: BondAndSettlement, yield_rate: Decimal
) -> None:
    bond, settlement = bond_and_settlement
    first = price_from_yield(bond, settlement, yield_rate)
    second = price_from_yield(bond, settlement, yield_rate)
    assert first == second
    first_report = explain_price(bond, settlement, yield_rate)
    second_report = explain_price(bond, settlement, yield_rate)
    assert first_report == second_report


@given(bond_and_settlement=general_bond_and_settlement(), yield_rate=yield_rates())
def test_both_yield_conventions_price_to_a_positive_finite_number(
    bond_and_settlement: BondAndSettlement, yield_rate: Decimal
) -> None:
    bond, settlement = bond_and_settlement
    periodic = price_from_yield(bond, settlement, yield_rate, YieldConvention.PERIODIC)
    annual = price_from_yield(bond, settlement, yield_rate, YieldConvention.ANNUAL_EFFECTIVE)
    # Not expected to be equal to each other (different compounding) - just
    # both well-defined.
    assert periodic.dirty_price > 0
    assert annual.dirty_price > 0


_REPRESENTATIVE_CURVE = ZeroCurve(
    points=(
        (Decimal(1), Decimal("0.070")),
        (Decimal(3), Decimal("0.072")),
        (Decimal(5), Decimal("0.074")),
        (Decimal(10), Decimal("0.076")),
        (Decimal(30), Decimal("0.078")),
    )
)


@given(bond_and_settlement=general_bond_and_settlement(), spread=yield_rates())
def test_zspread_round_trips(bond_and_settlement: BondAndSettlement, spread: Decimal) -> None:
    bond, settlement = bond_and_settlement
    target_price = price_with_zspread(bond, settlement, _REPRESENTATIVE_CURVE, spread)
    solved = solve_zspread(bond, settlement, _REPRESENTATIVE_CURVE, target_price)
    with decimal.localcontext(DECIMAL_CONTEXT):
        assert abs(solved - spread) < Decimal("1E-8")


@given(
    bond_and_settlement=general_bond_and_settlement(),
    spread=yield_rates(),
    bump=yield_rates(),
)
def test_price_strictly_decreases_as_zspread_increases(
    bond_and_settlement: BondAndSettlement, spread: Decimal, bump: Decimal
) -> None:
    bond, settlement = bond_and_settlement
    if bump <= 0:
        bump = -bump + Decimal("0.0001")
    low = price_with_zspread(bond, settlement, _REPRESENTATIVE_CURVE, spread)
    high = price_with_zspread(bond, settlement, _REPRESENTATIVE_CURVE, spread + bump)
    assert high < low
