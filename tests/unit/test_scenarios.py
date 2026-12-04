from datetime import date
from decimal import Decimal

from bondengine.instruments.termsheet import TermSheet
from bondengine.pricing.reference import price_from_yield
from bondengine.pricing.risk import compute_risk
from bondengine.pricing.scenarios import DEFAULT_SHOCKS_BPS, compute_risk_scenarios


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


def test_zero_shock_matches_price_from_yield_and_compute_risk_exactly() -> None:
    bond = _bond()
    settlement = date(2024, 6, 1)
    base_yield = Decimal("0.085")

    scenarios = compute_risk_scenarios(bond, settlement, base_yield)
    zero_shock = next(s for s in scenarios if s.yield_shock_bps == 0)

    direct_price = price_from_yield(bond, settlement, base_yield)
    direct_risk = compute_risk(bond, settlement, base_yield)

    assert zero_shock.yield_rate == base_yield
    assert zero_shock.clean_price == direct_price.clean_price
    assert zero_shock.dirty_price == direct_price.dirty_price
    assert zero_shock.modified_duration == direct_risk.modified_duration
    assert zero_shock.convexity == direct_risk.convexity
    assert zero_shock.pv01 == direct_risk.pv01


def test_scenarios_cover_every_requested_shock_in_order() -> None:
    bond = _bond()
    settlement = date(2024, 6, 1)
    scenarios = compute_risk_scenarios(bond, settlement, Decimal("0.08"))
    assert [s.yield_shock_bps for s in scenarios] == list(DEFAULT_SHOCKS_BPS)


def test_price_strictly_decreases_as_shock_increases() -> None:
    bond = _bond()
    settlement = date(2024, 6, 1)
    scenarios = compute_risk_scenarios(bond, settlement, Decimal("0.08"))
    prices = [s.clean_price for s in scenarios]
    assert prices == sorted(prices, reverse=True)


def test_custom_shock_list_is_honored() -> None:
    bond = _bond()
    settlement = date(2024, 6, 1)
    custom_shocks = (Decimal(-25), Decimal(0), Decimal(25))
    scenarios = compute_risk_scenarios(bond, settlement, Decimal("0.08"), shocks_bps=custom_shocks)
    assert [s.yield_shock_bps for s in scenarios] == list(custom_shocks)
