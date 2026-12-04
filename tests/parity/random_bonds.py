"""Seeded random bond generation for bulk parity checks (plain `random`,
not Hypothesis - this is a "generate N and compare" check, not a
shrinking property test)."""

from __future__ import annotations

import random
from datetime import date, timedelta
from decimal import Decimal

from bondengine.conventions.daycount import DAYCOUNT_REGISTRY
from bondengine.instruments.termsheet import TermSheet
from bondengine.schedule.generator import shift_months

FREQUENCIES = (1, 2, 3, 4, 6, 12)


def random_bond(rng: random.Random) -> TermSheet:
    issue = date(rng.randint(2015, 2035), rng.randint(1, 12), rng.randint(1, 28))
    frequency = rng.choice(FREQUENCIES)
    maturity = shift_months(issue, rng.randint(1, 240))
    coupon_rate = Decimal(rng.randint(0, 2000)) / Decimal(10000)  # 0%-20%, 4dp
    day_count = rng.choice(DAYCOUNT_REGISTRY.names())
    return TermSheet(
        face_value=Decimal(100),
        coupon_rate=coupon_rate,
        frequency=frequency,
        issue_date=issue,
        maturity_date=maturity,
        day_count=day_count,
    )


def random_settlement(rng: random.Random, bond: TermSheet) -> date:
    span = (bond.maturity_date - bond.issue_date).days
    offset = rng.randint(0, max(span - 1, 0))
    return bond.issue_date + timedelta(days=offset)


def random_yield(rng: random.Random) -> Decimal:
    return Decimal(rng.randint(-5000, 50000)) / Decimal(10000)  # -0.5 to 5.0
