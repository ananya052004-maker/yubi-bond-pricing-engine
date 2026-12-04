#!/usr/bin/env python3
"""Standalone benchmark entry point. Writes bench/results.json.

Thin wrapper around bondengine.pricing.benchmark.run_full_benchmark - the
real logic lives in the package so it's importable and testable; this
script is here because the project brief's layout expects bench/ to hold
the runnable benchmark script.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from bondengine.pricing.benchmark import run_full_benchmark  # noqa: E402


def main() -> int:
    report = run_full_benchmark()
    output_path = Path(__file__).resolve().parent / "results.json"
    output_path.write_text(json.dumps(report.to_dict(), indent=2) + "\n")

    print(f"Environment: {report.environment}")
    print("Single-bond latency (reference engine, Decimal):")
    print(
        f"  p50={report.single_bond_latency.p50_us:.2f}us "
        f"p95={report.single_bond_latency.p95_us:.2f}us "
        f"p99={report.single_bond_latency.p99_us:.2f}us "
        f"(n={report.single_bond_latency.repetitions})"
    )
    print("Batch throughput (NumPy engine):")
    for result in report.batch_throughput:
        print(
            f"  {result.n_bonds:>7,} bonds: {result.bonds_per_second:,.0f} bonds/sec "
            f"({result.seconds:.4f}s)"
        )
    print(f"Wrote {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
