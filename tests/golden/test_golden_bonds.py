"""Hand-worked golden examples, each with its derivation recorded in
data/golden/golden_bonds.json's `source` field - every expected value is
independently derived (closed-form annuity/discounting arithmetic, not
by calling bondengine), so a passing test means the engine reproduces a
value computed a completely different way, not just internal
self-consistency.
"""

import decimal
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from bondengine import DECIMAL_CONTEXT
from bondengine.instruments.termsheet import TermSheet
from bondengine.pricing.reference import YieldConvention, price_from_yield

GOLDEN_FILE = Path("data/golden/golden_bonds.json")
TOLERANCE = Decimal("1E-25")  # closed-form reference computed at 40-digit precision


def _load_cases() -> list[dict[str, str]]:
    return json.loads(GOLDEN_FILE.read_text())


@pytest.mark.parametrize("case", _load_cases(), ids=lambda c: c["name"])
def test_golden_bond_matches_independently_derived_price(case: dict[str, str]) -> None:
    bond = TermSheet(
        face_value=Decimal(100),
        coupon_rate=Decimal(case["coupon_rate"]),
        frequency=int(case["frequency"]),
        issue_date=date.fromisoformat(case["issue_date"]),
        maturity_date=date.fromisoformat(case["maturity_date"]),
        day_count=case["day_count"],
    )
    settlement = date.fromisoformat(case["settlement_date"])
    yield_rate = Decimal(case["yield_rate"])
    convention = YieldConvention(case["yield_convention"])

    result = price_from_yield(bond, settlement, yield_rate, convention)

    expected_clean = Decimal(case["expected_clean_price"])
    expected_accrued = Decimal(case["expected_accrued_interest"])

    with decimal.localcontext(DECIMAL_CONTEXT):
        assert abs(result.clean_price - expected_clean) < TOLERANCE, (
            f"{case['name']}: got {result.clean_price}, expected {expected_clean} "
            f"(source: {case['source']})"
        )
        assert abs(result.accrued_interest - expected_accrued) < TOLERANCE
