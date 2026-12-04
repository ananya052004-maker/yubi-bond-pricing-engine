"""Benchmark logic: single-bond latency (reference engine) and batch
throughput (NumPy engine). `bench/benchmark.py` is a thin script wrapper
around `run_full_benchmark` so `make bench` has a standalone entry point;
the CLI's `bench` subcommand calls the same function.
"""

from __future__ import annotations

import os
import platform
import random
import time
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal

import numpy as np

from bondengine.conventions.daycount import DAYCOUNT_REGISTRY
from bondengine.instruments.termsheet import TermSheet
from bondengine.pricing.batch import BatchMatrices, build_batch_matrices, price_from_matrices
from bondengine.pricing.reference import price_from_yield
from bondengine.schedule.generator import shift_months

FREQUENCIES = (1, 2, 3, 4, 6, 12)
BATCH_SIZES = (1_000, 10_000, 100_000)
SINGLE_BOND_REPETITIONS = 2_000
REPRESENTATIVE_POOL_SIZE = 200


@dataclass(frozen=True, slots=True)
class LatencyStats:
    p50_us: float
    p95_us: float
    p99_us: float
    repetitions: int


@dataclass(frozen=True, slots=True)
class ThroughputResult:
    n_bonds: int
    seconds: float
    bonds_per_second: float


@dataclass(frozen=True, slots=True)
class BenchmarkReport:
    environment: dict[str, str]
    single_bond_latency: LatencyStats
    batch_throughput: list[ThroughputResult]

    def to_dict(self) -> dict[str, object]:
        return {
            "environment": self.environment,
            "single_bond_latency_reference_engine": asdict(self.single_bond_latency),
            "batch_throughput_numpy_engine": [asdict(r) for r in self.batch_throughput],
        }


def environment_info() -> dict[str, str]:
    return {
        "platform": platform.platform(),
        "processor": platform.processor() or platform.machine(),
        "python_version": platform.python_version(),
        "numpy_version": np.__version__,
        "cpu_count": str(os.cpu_count()),
    }


def _representative_pool(rng: random.Random, size: int) -> list[TermSheet]:
    """A diverse but fixed pool of bonds (frequencies, day counts,
    maturities), reused (tiled) to build larger batches. Throughput is
    about the pricing kernel's speed, not about generating fresh unique
    bonds, so reusing a representative pool rather than drawing size-many
    distinct bonds is a deliberate, documented choice (see docs/DECISIONS.md)."""
    pool = []
    for _ in range(size):
        issue = date(rng.randint(2015, 2035), rng.randint(1, 12), rng.randint(1, 28))
        frequency = rng.choice(FREQUENCIES)
        maturity = shift_months(issue, rng.randint(12, 240))
        coupon_rate = Decimal(rng.randint(0, 2000)) / Decimal(10000)
        day_count = rng.choice(DAYCOUNT_REGISTRY.names())
        pool.append(
            TermSheet(
                face_value=Decimal(100),
                coupon_rate=coupon_rate,
                frequency=frequency,
                issue_date=issue,
                maturity_date=maturity,
                day_count=day_count,
            )
        )
    return pool


def benchmark_single_bond_latency(
    bonds: list[TermSheet], repetitions: int = SINGLE_BOND_REPETITIONS
) -> LatencyStats:
    bond = bonds[0]
    settlement = bond.issue_date
    yield_rate = Decimal("0.08")

    durations_us = []
    for _ in range(repetitions):
        start = time.perf_counter()
        price_from_yield(bond, settlement, yield_rate)
        durations_us.append((time.perf_counter() - start) * 1_000_000)

    durations_us.sort()
    n = len(durations_us)
    return LatencyStats(
        p50_us=durations_us[int(n * 0.50)],
        p95_us=durations_us[int(n * 0.95)],
        p99_us=min(durations_us[int(n * 0.99)], durations_us[-1]),
        repetitions=repetitions,
    )


def benchmark_batch_throughput(
    pool: list[TermSheet], sizes: tuple[int, ...] = BATCH_SIZES
) -> list[ThroughputResult]:
    settlements = [bond.issue_date for bond in pool]
    matrices = build_batch_matrices(pool, settlements)
    results = []
    for size in sizes:
        repeats = -(-size // len(pool))  # ceil division
        tiled_periods = np.tile(matrices.periods, (repeats, 1))[:size]
        tiled_amounts = np.tile(matrices.amounts, (repeats, 1))[:size]
        tiled_frequency = np.tile(matrices.frequency, repeats)[:size]
        tiled_accrued = np.tile(matrices.accrued_interest, repeats)[:size]
        tiled = BatchMatrices(
            periods=tiled_periods,
            amounts=tiled_amounts,
            frequency=tiled_frequency,
            accrued_interest=tiled_accrued,
        )
        yield_rates = np.full(size, 0.08, dtype=np.float64)

        start = time.perf_counter()
        price_from_matrices(tiled, yield_rates)
        elapsed = time.perf_counter() - start

        results.append(
            ThroughputResult(n_bonds=size, seconds=elapsed, bonds_per_second=size / elapsed)
        )
    return results


def run_full_benchmark(seed: int = 20261203) -> BenchmarkReport:
    rng = random.Random(seed)
    pool = _representative_pool(rng, REPRESENTATIVE_POOL_SIZE)
    return BenchmarkReport(
        environment=environment_info(),
        single_bond_latency=benchmark_single_bond_latency(pool),
        batch_throughput=benchmark_batch_throughput(pool),
    )
