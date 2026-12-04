import decimal
from datetime import date
from decimal import Decimal

from bondengine import DECIMAL_CONTEXT
from bondengine.instruments.termsheet import TermSheet
from bondengine.pricing.explain import explain_price
from bondengine.pricing.reference import price_from_yield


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


def test_explain_lines_sum_to_dirty_price_exactly() -> None:
    bond = _bond()
    report = explain_price(bond, settlement_date=date(2024, 6, 1), yield_rate=Decimal("0.085"))
    with decimal.localcontext(DECIMAL_CONTEXT):
        total_pv = sum((line.present_value for line in report.lines), start=Decimal(0))
        assert total_pv == report.dirty_price


def test_explain_matches_price_from_yield() -> None:
    bond = _bond()
    settlement = date(2024, 6, 1)
    yield_rate = Decimal("0.085")
    report = explain_price(bond, settlement, yield_rate)
    result = price_from_yield(bond, settlement, yield_rate)
    assert report.dirty_price == result.dirty_price
    assert report.clean_price == result.clean_price
    assert report.accrued_interest == result.accrued_interest


def test_explain_covers_every_remaining_period() -> None:
    bond = _bond()
    report = explain_price(bond, settlement_date=date(2025, 6, 1), yield_rate=Decimal("0.08"))
    # issued 2024-01-15, 6 coupons total; by mid-2025 two have already paid
    # (2024-07-15 and 2025-01-15), so the next one due is 2025-07-15.
    assert len(report.lines) == 4
    assert report.lines[0].due_date == date(2025, 7, 15)
    assert report.lines[-1].due_date == date(2027, 1, 15)
    assert report.lines[-1].principal_amount == Decimal(100)


def test_explain_line_discount_factors_decrease_further_out() -> None:
    bond = _bond()
    report = explain_price(bond, settlement_date=date(2024, 6, 1), yield_rate=Decimal("0.08"))
    factors = [line.discount_factor for line in report.lines]
    assert factors == sorted(factors, reverse=True)
