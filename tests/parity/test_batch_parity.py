"""Batch (NumPy float64) must agree with the reference (Decimal) pricer.

5,000 random bonds, fixed seed for reproducibility - the brief's "two
engines, one truth" design is only as good as this test.
"""

import random
from decimal import Decimal

import numpy as np

from bondengine.pricing.batch import price_batch
from bondengine.pricing.reference import price_from_yield

from .random_bonds import random_bond, random_settlement, random_yield

N_BONDS = 5000
TOLERANCE = 1e-8  # price per 100, as specified in the project brief


def test_batch_matches_reference_on_five_thousand_random_bonds() -> None:
    rng = random.Random(20261203)
    bonds = []
    settlements = []
    yields = []
    for _ in range(N_BONDS):
        bond = random_bond(rng)
        bonds.append(bond)
        settlements.append(random_settlement(rng, bond))
        yields.append(random_yield(rng))

    reference_clean = [
        float(price_from_yield(bond, settlement, yield_rate).clean_price)
        for bond, settlement, yield_rate in zip(bonds, settlements, yields, strict=True)
    ]

    batch_result = price_batch(bonds, settlements, np.asarray([float(y) for y in yields]))

    max_abs_error = 0.0
    worst_index = -1
    for i, (ref, batch_price) in enumerate(
        zip(reference_clean, batch_result.clean_price, strict=True)
    ):
        error = abs(ref - batch_price)
        if error > max_abs_error:
            max_abs_error = error
            worst_index = i

    assert max_abs_error < TOLERANCE, (
        f"worst mismatch at bond {worst_index}: reference={reference_clean[worst_index]} "
        f"batch={batch_result.clean_price[worst_index]} error={max_abs_error} "
        f"bond={bonds[worst_index]} settlement={settlements[worst_index]} "
        f"yield={yields[worst_index]}"
    )


def test_batch_accrued_interest_matches_reference_exactly_enough() -> None:
    rng = random.Random(7)
    bonds = [random_bond(rng) for _ in range(200)]
    settlements = [random_settlement(rng, bond) for bond in bonds]
    yields = [random_yield(rng) for _ in bonds]

    batch_result = price_batch(bonds, settlements, np.asarray([float(y) for y in yields]))
    for bond, settlement, batch_accrued in zip(
        bonds, settlements, batch_result.accrued_interest, strict=True
    ):
        reference_accrued = float(
            price_from_yield(bond, settlement, Decimal("0.05")).accrued_interest
        )
        assert abs(reference_accrued - batch_accrued) < TOLERANCE
