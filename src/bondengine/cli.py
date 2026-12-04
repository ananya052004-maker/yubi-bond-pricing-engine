"""Command-line entry point: `python -m bondengine.cli <subcommand>`."""

import argparse
import json
import sys
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path

from bondengine import DECIMAL_CONTEXT
from bondengine.instruments.termsheet import TermSheet
from bondengine.pricing.explain import explain_price
from bondengine.pricing.reference import YieldConvention, price_from_yield

Handler = Callable[[argparse.Namespace], int]


def _cmd_hello(_args: argparse.Namespace) -> int:
    print("bondengine: deterministic bond pricing engine for Indian corporate bonds")
    print(f"python: {sys.version.split()[0]}")
    print(f"decimal context: prec={DECIMAL_CONTEXT.prec} rounding={DECIMAL_CONTEXT.rounding}")
    return 0


def _cmd_bench(_args: argparse.Namespace) -> int:
    from bondengine.pricing.benchmark import run_full_benchmark

    report = run_full_benchmark()
    output_path = Path("bench/results.json")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report.to_dict(), indent=2) + "\n")

    print(f"Environment: {report.environment}")
    print("Single-bond latency (reference engine, Decimal):")
    latency = report.single_bond_latency
    print(
        f"  p50={latency.p50_us:.2f}us p95={latency.p95_us:.2f}us "
        f"p99={latency.p99_us:.2f}us (n={latency.repetitions})"
    )
    print("Batch throughput (NumPy engine):")
    for result in report.batch_throughput:
        print(f"  {result.n_bonds:>7,} bonds: {result.bonds_per_second:,.0f} bonds/sec")
    print(f"Wrote {output_path}")
    return 0


def _cmd_demo(args: argparse.Namespace) -> int:
    sample_path = Path(args.file)
    entries = json.loads(sample_path.read_text())

    print(f"{'Name':<32} {'Clean':>10} {'Dirty':>10} {'Accrued':>9} {'Yield':>8}")
    print("-" * 73)
    first_report = None
    first_name = None
    for entry in entries:
        term_sheet = TermSheet(**entry["term_sheet"])
        settlement = date.fromisoformat(entry["settlement_date"])
        yield_rate = Decimal(entry["yield_rate"])
        convention = YieldConvention(entry.get("yield_convention", "periodic"))
        result = price_from_yield(term_sheet, settlement, yield_rate, convention)
        print(
            f"{entry['name']:<32} {float(result.clean_price):>10.4f} "
            f"{float(result.dirty_price):>10.4f} {float(result.accrued_interest):>9.4f} "
            f"{float(yield_rate) * 100:>7.3f}%"
        )
        if first_report is None:
            first_report = explain_price(term_sheet, settlement, yield_rate, convention)
            first_name = entry["name"]

    if first_report is not None:
        print()
        print(f"Explain breakdown: {first_name}")
        print(f"settlement={first_report.settlement_date} yield={first_report.yield_rate}")
        print(
            f"{'Due date':<12} {'Payment date':<14} {'Stub':>5} {'Coupon':>9} "
            f"{'Principal':>10} {'DCF':>10} {'Disc.factor':>12} {'PV':>10}"
        )
        for line in first_report.lines:
            print(
                f"{line.due_date!s:<12} {line.payment_date!s:<14} "
                f"{'yes' if line.is_stub else 'no':>5} {float(line.coupon_amount):>9.4f} "
                f"{float(line.principal_amount):>10.4f} {float(line.day_count_fraction):>10.6f} "
                f"{float(line.discount_factor):>12.8f} {float(line.present_value):>10.4f}"
            )
        print(f"{'TOTAL':<12} {'':<14} {'':>5} {'':>9} {'':>10} {'':>10} {'':>12} ", end="")
        print(f"{float(first_report.dirty_price):>10.4f}  (dirty price)")
        print(f"accrued interest: {float(first_report.accrued_interest):.4f}")
        print(f"clean price:      {float(first_report.clean_price):.4f}")
    return 0


def _cmd_price(args: argparse.Namespace) -> int:
    term_sheet = TermSheet(
        face_value=Decimal(args.face_value),
        coupon_rate=Decimal(args.coupon_rate),
        frequency=args.frequency,
        issue_date=date.fromisoformat(args.issue_date),
        maturity_date=date.fromisoformat(args.maturity_date),
        day_count=args.day_count,
        business_day_convention=args.business_day_convention,
        calendar_name=args.calendar_name,
    )
    settlement = date.fromisoformat(args.settlement_date)
    yield_rate = Decimal(args.yield_rate)
    convention = YieldConvention(args.yield_convention)
    try:
        result = price_from_yield(term_sheet, settlement, yield_rate, convention)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"clean price:      {result.clean_price}")
    print(f"dirty price:      {result.dirty_price}")
    print(f"accrued interest: {result.accrued_interest}")
    return 0


def _cmd_not_yet(name: str, phase: int) -> Handler:
    def handler(_args: argparse.Namespace) -> int:
        print(f"'{name}' is not implemented yet (built in Phase {phase}).")
        return 1

    return handler


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bondengine")
    subparsers = parser.add_subparsers(dest="command", required=True)

    hello = subparsers.add_parser("hello", help="print environment/version info")
    hello.set_defaults(handler=_cmd_hello)

    demo = subparsers.add_parser(
        "demo", help="price data/sample_bonds.json and show an explain breakdown"
    )
    demo.add_argument("--file", default="data/sample_bonds.json")
    demo.set_defaults(handler=_cmd_demo)

    bench = subparsers.add_parser("bench", help="run the latency/throughput benchmark suite")
    bench.set_defaults(handler=_cmd_bench)

    price = subparsers.add_parser("price", help="price a single term sheet from the command line")
    price.add_argument("--face-value", dest="face_value", default="100")
    price.add_argument("--coupon-rate", dest="coupon_rate", required=True)
    price.add_argument("--frequency", type=int, required=True)
    price.add_argument("--issue-date", dest="issue_date", required=True)
    price.add_argument("--maturity-date", dest="maturity_date", required=True)
    price.add_argument("--day-count", dest="day_count", default="ACT_ACT_INDIA")
    price.add_argument(
        "--business-day-convention", dest="business_day_convention", default="MODIFIED_FOLLOWING"
    )
    price.add_argument("--calendar", dest="calendar_name", default="india_nse")
    price.add_argument("--settlement-date", dest="settlement_date", required=True)
    price.add_argument("--yield-rate", dest="yield_rate", required=True)
    price.add_argument(
        "--yield-convention",
        dest="yield_convention",
        default="periodic",
        choices=["periodic", "annual_effective"],
    )
    price.set_defaults(handler=_cmd_price)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    handler: Handler = args.handler
    return handler(args)


if __name__ == "__main__":
    raise SystemExit(main())
