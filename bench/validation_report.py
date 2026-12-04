#!/usr/bin/env python3
"""Pricing Validation Report: real, measured agreement between bondengine
and an external oracle (QuantLib), and between the batch and reference
engines - writes docs/VALIDATION_REPORT.md and bench/validation_report.json
from an actual run every time, never hand-typed numbers.

Deliberately a standalone script, not a live API endpoint: QuantLib is a
test/dev-only dependency (see docs/DECISIONS.md, Phase 0) - the runtime
API image never installs it, and a `/validate` endpoint would require it
on every request, quietly turning a heavy external oracle into a
production dependency for a check that doesn't change between requests
anyway. Running this script (`make validate`) and publishing its output
is the honest way to show the evidence without that cost.

Scope is stated explicitly, not claimed as universal parity: QuantLib
comparison covers ACT_ACT_ICMA (full clean/dirty price + accrued) and
ACT_365F/ACT_360/THIRTY_360 (accrued only) - see
tests/parity/quantlib_helpers.py for exactly why those are the only
checks that are mathematically meaningful. ACT_ACT_INDIA has no QuantLib
equivalent and is explicitly marked NOT_COVERED below, not silently
omitted.
"""

from __future__ import annotations

import json
import random
import sys
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

import numpy as np  # noqa: E402
import QuantLib as ql  # noqa: E402

from bondengine.instruments.termsheet import TermSheet  # noqa: E402
from bondengine.pricing.batch import price_batch  # noqa: E402
from bondengine.pricing.reference import accrued_interest, price_from_yield  # noqa: E402
from tests.parity.quantlib_helpers import (  # noqa: E402
    accrued_with_quantlib_fixed_basis,
    price_with_quantlib_act_act_icma,
)
from tests.parity.random_bonds import random_bond, random_settlement, random_yield  # noqa: E402

PLAIN_BONDS = [
    # (issue, maturity, frequency, coupon_rate) - same fixtures as
    # tests/parity/test_quantlib_parity.py, reused rather than redefined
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
QUANTLIB_TOLERANCE = 1e-6
BATCH_TOLERANCE = 1e-8
BATCH_BOND_COUNT = 5000
BATCH_SEED = 20261203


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


@dataclass
class ConventionResult:
    convention: str
    checks: list[str]
    bonds_tested: int
    comparisons: int
    tolerance: float
    max_abs_diff: dict[str, float]
    result: str


def validate_act_act_icma() -> ConventionResult:
    max_diff = {"clean_price": 0.0, "dirty_price": 0.0, "accrued_interest": 0.0}
    comparisons = 0
    for issue, maturity, frequency, coupon_rate in PLAIN_BONDS:
        bond = _bond(issue, maturity, frequency, coupon_rate, "ACT_ACT_ICMA")
        for settlement, yield_rate in _valid_settlements(issue, maturity):
            ours = price_from_yield(bond, settlement, yield_rate)
            theirs = price_with_quantlib_act_act_icma(
                issue, maturity, frequency, coupon_rate, settlement, yield_rate
            )
            max_diff["clean_price"] = max(
                max_diff["clean_price"], abs(float(ours.clean_price) - theirs.clean_price)
            )
            max_diff["dirty_price"] = max(
                max_diff["dirty_price"], abs(float(ours.dirty_price) - theirs.dirty_price)
            )
            max_diff["accrued_interest"] = max(
                max_diff["accrued_interest"],
                abs(float(ours.accrued_interest) - theirs.accrued_interest),
            )
            comparisons += 1
    passed = all(v < QUANTLIB_TOLERANCE for v in max_diff.values())
    return ConventionResult(
        "ACT_ACT_ICMA",
        ["clean_price", "dirty_price", "accrued_interest"],
        len(PLAIN_BONDS),
        comparisons,
        QUANTLIB_TOLERANCE,
        max_diff,
        "PASS" if passed else "FAIL",
    )


def validate_fixed_basis(day_count: str) -> ConventionResult:
    max_diff = {"accrued_interest": 0.0}
    comparisons = 0
    for issue, maturity, frequency, coupon_rate in PLAIN_BONDS:
        bond = _bond(issue, maturity, frequency, coupon_rate, day_count)
        for settlement, _ in _valid_settlements(issue, maturity):
            ours = accrued_interest(bond, settlement)
            theirs = accrued_with_quantlib_fixed_basis(
                issue, maturity, frequency, coupon_rate, settlement, day_count
            )
            max_diff["accrued_interest"] = max(
                max_diff["accrued_interest"], abs(float(ours) - theirs)
            )
            comparisons += 1
    passed = max_diff["accrued_interest"] < QUANTLIB_TOLERANCE
    return ConventionResult(
        day_count,
        ["accrued_interest"],
        len(PLAIN_BONDS),
        comparisons,
        QUANTLIB_TOLERANCE,
        max_diff,
        "PASS" if passed else "FAIL",
    )


def validate_batch_vs_reference() -> dict[str, object]:
    rng = random.Random(BATCH_SEED)
    bonds, settlements, yields = [], [], []
    for _ in range(BATCH_BOND_COUNT):
        bond = random_bond(rng)
        bonds.append(bond)
        settlements.append(random_settlement(rng, bond))
        yields.append(random_yield(rng))

    reference_prices = [
        float(price_from_yield(b, s, y).clean_price)
        for b, s, y in zip(bonds, settlements, yields, strict=True)
    ]
    batch_result = price_batch(bonds, settlements, np.asarray([float(y) for y in yields]))
    max_diff = max(
        abs(r - b) for r, b in zip(reference_prices, batch_result.clean_price, strict=True)
    )
    return {
        "bonds_tested": BATCH_BOND_COUNT,
        "tolerance": BATCH_TOLERANCE,
        "max_abs_diff_clean_price": max_diff,
        "result": "PASS" if max_diff < BATCH_TOLERANCE else "FAIL",
    }


def run_validation() -> dict[str, object]:
    icma = validate_act_act_icma()
    fixed_basis = [validate_fixed_basis(dc) for dc in ("ACT_365F", "ACT_360", "THIRTY_360")]
    not_covered = {
        "convention": "ACT_ACT_INDIA",
        "status": "NOT_COVERED",
        "reason": (
            "QuantLib has no direct equivalent of the SEBI-specific ACT_ACT_INDIA "
            "convention (a single 366-vs-365-day-year switch, not full ISDA "
            "actual/actual) - comparing it against QuantLib's ActualActual(ISDA), "
            "which uses a different algorithm, would not be a meaningful external "
            "check. See docs/DECISIONS.md, Phase 1 and Phase 7."
        ),
    }
    return {
        "meta": {
            "quantlib_version": ql.__version__,
            "numpy_version": np.__version__,
        },
        "external_validation_vs_quantlib": [
            asdict(icma),
            *[asdict(r) for r in fixed_basis],
            not_covered,
        ],
        "internal_validation_batch_vs_reference": validate_batch_vs_reference(),
    }


def _format_markdown(report: dict[str, object]) -> str:
    lines = [
        "# Pricing Validation Report",
        "",
        "Generated by `make validate` (`bench/validation_report.py`) from an "
        "actual run against QuantLib and the batch engine - not hand-typed.",
        "",
        f"QuantLib {report['meta']['quantlib_version']}, NumPy {report['meta']['numpy_version']}.",
        "",
        "## External validation vs. QuantLib",
        "",
        "| Convention | Checks | Bonds | Comparisons | Tolerance | Max abs diff | Result |",
        "|---|---|---|---|---|---|---|",
    ]
    for entry in report["external_validation_vs_quantlib"]:
        if entry.get("status") == "NOT_COVERED":
            lines.append(
                f"| {entry['convention']} | - | - | - | - | - | "
                f"**NOT COVERED** ({entry['reason'][:60]}...) |"
            )
            continue
        max_diff_str = ", ".join(f"{k}={v:.2e}" for k, v in entry["max_abs_diff"].items())
        lines.append(
            f"| {entry['convention']} | {', '.join(entry['checks'])} | "
            f"{entry['bonds_tested']} | {entry['comparisons']} | "
            f"{entry['tolerance']:.0e} | {max_diff_str} | **{entry['result']}** |"
        )

    batch = report["internal_validation_batch_vs_reference"]
    lines += [
        "",
        "## Internal validation: batch (NumPy) engine vs. reference (Decimal) engine",
        "",
        f"- Bonds tested: {batch['bonds_tested']:,}",
        f"- Tolerance: {batch['tolerance']:.0e} on clean price per 100 face value",
        f"- Max absolute difference observed: {batch['max_abs_diff_clean_price']:.2e}",
        f"- Result: **{batch['result']}**",
        "",
        "## What this does not claim",
        "",
        "- Not universal parity: only the conventions and bond structures listed "
        "above were checked, on plain (option-free, bullet, non-stub) fixed-rate "
        "bonds at the settlement/yield combinations in "
        "`bench/validation_report.py`.",
        "- ACT_ACT_INDIA (the convention that actually governs most Indian "
        "corporate bonds) has no QuantLib equivalent and is explicitly marked "
        "not covered above, not silently skipped.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    report = run_validation()

    json_path = PROJECT_ROOT / "bench" / "validation_report.json"
    json_path.write_text(json.dumps(report, indent=2) + "\n")

    markdown_path = PROJECT_ROOT / "docs" / "VALIDATION_REPORT.md"
    markdown_path.write_text(_format_markdown(report))

    for entry in report["external_validation_vs_quantlib"]:
        if entry.get("status") == "NOT_COVERED":
            print(f"{entry['convention']}: NOT COVERED - {entry['reason']}")
        else:
            print(f"{entry['convention']}: {entry['result']} (max diff: {entry['max_abs_diff']})")
    batch = report["internal_validation_batch_vs_reference"]
    print(
        f"Batch vs reference ({batch['bonds_tested']} bonds): {batch['result']} "
        f"(max diff: {batch['max_abs_diff_clean_price']:.2e})"
    )
    print(f"Wrote {json_path} and {markdown_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
