"""Vectorised NumPy pricer for many bonds at once.

Checked for parity with the reference pricer (tests/parity/).

Split into two stages deliberately: `build_batch_matrices` builds each
bond's schedule and cashflows the same way the reference engine does
(Decimal, one bond at a time - this cannot be vectorised, since each
bond's calendar/day-count/stub structure is genuinely bond-specific), and
`price_from_matrices` discounts and sums with plain NumPy float64
arithmetic across the whole batch at once. Real usage reprices the same
bonds against many yield scenarios far more often than it rebuilds their
schedules, so this is also where the throughput benchmark (bench/) times
the "batch" operation: only the second stage.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import numpy as np

from bondengine.conventions.daycount import DayCountContext
from bondengine.instruments.termsheet import TermSheet
from bondengine.pricing.cashflows import build_cashflows
from bondengine.pricing.reference import (
    YieldConvention,
    accrued_interest,
    build_schedule,
    resolve_conventions,
)


@dataclass(frozen=True, slots=True)
class BatchMatrices:
    """Everything `price_from_matrices` needs, precomputed and padded to a
    common width. Row i is bond i; padded (unused) cells are 0 in both
    `periods` and `amounts`, which is self-cancelling (0 * any finite
    discount factor is 0), so padding never affects the summed price."""

    periods: np.ndarray  # shape (n_bonds, max_cashflows), float64
    amounts: np.ndarray  # shape (n_bonds, max_cashflows), per 100 face value
    frequency: np.ndarray  # shape (n_bonds,)
    accrued_interest: np.ndarray  # shape (n_bonds,)


@dataclass(frozen=True, slots=True)
class BatchResult:
    dirty_price: np.ndarray
    clean_price: np.ndarray
    accrued_interest: np.ndarray


def _remaining_periods_and_amounts(
    bond: TermSheet, settlement_date: date
) -> tuple[list[float], list[float]]:
    schedule = build_schedule(bond)
    _, _, day_count = resolve_conventions(bond)
    cashflows = build_cashflows(schedule, bond.coupon_rate, bond.frequency, day_count)

    current_index = next(
        (i for i, p in enumerate(schedule.periods) if p.period_end_due > settlement_date), None
    )
    if current_index is None:
        raise ValueError(
            f"settlement_date ({settlement_date}) must be strictly before "
            f"maturity_date ({bond.maturity_date})"
        )

    current = schedule.periods[current_index]
    context = DayCountContext(current.period_start_due, current.period_end_due, bond.frequency)
    elapsed = day_count.fraction(current.period_start_due, settlement_date, context)
    full = day_count.fraction(current.period_start_due, current.period_end_due, context)
    fraction_remaining = float(Decimal(1) - elapsed / full)

    periods = [
        fraction_remaining + offset for offset in range(len(schedule.periods) - current_index)
    ]
    amounts = [float(cf.total_amount) for cf in cashflows[current_index:]]
    return periods, amounts


def build_batch_matrices(
    bonds: Sequence[TermSheet], settlement_dates: Sequence[date]
) -> BatchMatrices:
    n = len(bonds)
    per_bond_periods: list[list[float]] = []
    per_bond_amounts: list[list[float]] = []
    frequency = np.empty(n, dtype=np.float64)
    accrued = np.empty(n, dtype=np.float64)

    for i, (bond, settlement) in enumerate(zip(bonds, settlement_dates, strict=True)):
        periods, amounts = _remaining_periods_and_amounts(bond, settlement)
        per_bond_periods.append(periods)
        per_bond_amounts.append(amounts)
        frequency[i] = bond.frequency
        accrued[i] = float(accrued_interest(bond, settlement))

    max_len = max((len(p) for p in per_bond_periods), default=0)
    periods_matrix = np.zeros((n, max_len), dtype=np.float64)
    amounts_matrix = np.zeros((n, max_len), dtype=np.float64)
    for i, (periods, amounts) in enumerate(zip(per_bond_periods, per_bond_amounts, strict=True)):
        periods_matrix[i, : len(periods)] = periods
        amounts_matrix[i, : len(amounts)] = amounts

    return BatchMatrices(
        periods=periods_matrix,
        amounts=amounts_matrix,
        frequency=frequency,
        accrued_interest=accrued,
    )


def price_from_matrices(
    matrices: BatchMatrices,
    yield_rates: np.ndarray,
    yield_convention: YieldConvention = YieldConvention.PERIODIC,
) -> BatchResult:
    f = matrices.frequency[:, None]
    y = yield_rates[:, None]
    if yield_convention is YieldConvention.PERIODIC:
        discount = np.power(1.0 + y / f, -matrices.periods)
    else:
        discount = np.power(1.0 + y, -(matrices.periods / f))

    dirty = (matrices.amounts * discount).sum(axis=1)
    clean = dirty - matrices.accrued_interest
    return BatchResult(
        dirty_price=dirty, clean_price=clean, accrued_interest=matrices.accrued_interest
    )


def price_batch(
    bonds: Sequence[TermSheet],
    settlement_dates: Sequence[date],
    yield_rates: np.ndarray,
    yield_convention: YieldConvention = YieldConvention.PERIODIC,
) -> BatchResult:
    """Convenience one-shot call: build matrices, then price. Prefer
    `build_batch_matrices` + `price_from_matrices` directly when repricing
    the same bonds against multiple yield scenarios."""
    matrices = build_batch_matrices(bonds, settlement_dates)
    return price_from_matrices(matrices, yield_rates, yield_convention)
