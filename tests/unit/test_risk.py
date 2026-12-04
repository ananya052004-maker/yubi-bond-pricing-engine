import decimal
from datetime import date
from decimal import Decimal

from bondengine import DECIMAL_CONTEXT
from bondengine.instruments.termsheet import TermSheet
from bondengine.pricing.reference import YieldConvention, price_from_yield
from bondengine.pricing.risk import compute_risk, modified_duration_bump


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


def test_zero_coupon_macaulay_duration_equals_time_to_maturity() -> None:
    bond = _bond(
        coupon_rate=Decimal(0),
        issue_date=date(2024, 1, 1),
        maturity_date=date(2029, 1, 1),
        frequency=2,
    )
    settlement = date(2024, 1, 1)
    risk = compute_risk(bond, settlement, yield_rate=Decimal("0.07"))
    # Exactly 5 years to maturity; only the final cash flow is nonzero, so
    # the PV-weighted average time collapses to exactly that.
    assert abs(risk.macaulay_duration - Decimal(5)) < Decimal("1E-20")


def test_analytic_modified_duration_matches_bump_and_reprice() -> None:
    bond = _bond()
    settlement = date(2024, 6, 1)
    yield_rate = Decimal("0.09")
    risk = compute_risk(bond, settlement, yield_rate)
    # A 1bp bump's central-difference truncation error (~1E-8 here) would
    # swamp a 1E-9 tolerance; a smaller bump tightens the numerical check
    # without changing what modified_duration_bump means.
    bumped = modified_duration_bump(bond, settlement, yield_rate, bump=Decimal("1E-6"))
    assert abs(risk.modified_duration - bumped) < Decimal("1E-9")


def test_convexity_is_positive_for_an_option_free_bond() -> None:
    bond = _bond()
    risk = compute_risk(bond, settlement_date=date(2024, 6, 1), yield_rate=Decimal("0.08"))
    assert risk.convexity > 0


def test_modified_duration_is_less_than_macaulay_for_positive_yield() -> None:
    bond = _bond()
    risk = compute_risk(bond, settlement_date=date(2024, 6, 1), yield_rate=Decimal("0.08"))
    assert risk.modified_duration < risk.macaulay_duration


def test_macaulay_duration_does_not_exceed_time_to_maturity() -> None:
    bond = _bond()
    settlement = date(2024, 6, 1)
    risk = compute_risk(bond, settlement, yield_rate=Decimal("0.08"))
    with decimal.localcontext(DECIMAL_CONTEXT):
        years_to_maturity = Decimal((bond.maturity_date - settlement).days) / Decimal(365)
        assert risk.macaulay_duration <= years_to_maturity


def test_pv01_matches_actual_bump_and_reprice_price_difference() -> None:
    bond = _bond()
    settlement = date(2024, 6, 1)
    yield_rate = Decimal("0.08")
    risk = compute_risk(bond, settlement, yield_rate)
    price_now = price_from_yield(bond, settlement, yield_rate).dirty_price
    price_bumped = price_from_yield(bond, settlement, yield_rate + Decimal("0.0001")).dirty_price
    with decimal.localcontext(DECIMAL_CONTEXT):
        assert risk.pv01 == price_now - price_bumped


def test_pv01_is_positive_for_a_yield_increase() -> None:
    bond = _bond()
    risk = compute_risk(bond, settlement_date=date(2024, 6, 1), yield_rate=Decimal("0.08"))
    assert risk.pv01 > 0


def test_risk_works_for_annual_effective_convention() -> None:
    bond = _bond()
    settlement = date(2024, 6, 1)
    yield_rate = Decimal("0.085")
    risk = compute_risk(
        bond, settlement, yield_rate, yield_convention=YieldConvention.ANNUAL_EFFECTIVE
    )
    bumped = modified_duration_bump(
        bond,
        settlement,
        yield_rate,
        yield_convention=YieldConvention.ANNUAL_EFFECTIVE,
        bump=Decimal("1E-6"),
    )
    assert abs(risk.modified_duration - bumped) < Decimal("1E-9")
    assert risk.convexity > 0
