"""Hypothesis strategies for random-but-valid bonds, settlements, and yields.

All generated dates use day-of-month 1-28 so `shift_months` never hits its
month-end clamping branch — that keeps "regular" (stub-free) bonds
actually stub-free by construction, and keeps unrelated invariants (e.g.
monotonicity) from accidentally depending on clamping behaviour that has
its own dedicated unit tests already (Phase 2).
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from hypothesis import strategies as st

from bondengine.conventions.daycount import DAYCOUNT_REGISTRY
from bondengine.instruments.termsheet import TermSheet
from bondengine.schedule.generator import shift_months

FREQUENCIES = (1, 2, 3, 4, 6, 12)


@st.composite
def clean_dates(draw: st.DrawFn) -> date:
    year = draw(st.integers(min_value=2015, max_value=2035))
    month = draw(st.integers(min_value=1, max_value=12))
    day = draw(st.integers(min_value=1, max_value=28))
    return date(year, month, day)


def coupon_rates() -> st.SearchStrategy[Decimal]:
    return st.decimals(min_value=Decimal(0), max_value=Decimal("0.20"), places=4)


def yield_rates() -> st.SearchStrategy[Decimal]:
    # Safely inside the domain (y > -frequency, y > -1) for every frequency
    # we generate, while still covering negative and very high yields.
    return st.decimals(min_value=Decimal("-0.5"), max_value=Decimal("5"), places=4)


@st.composite
def general_bonds(draw: st.DrawFn) -> TermSheet:
    """Any valid bond: may or may not have a front stub."""
    issue = draw(clean_dates())
    frequency = draw(st.sampled_from(FREQUENCIES))
    total_months = draw(st.integers(min_value=1, max_value=240))
    maturity = shift_months(issue, total_months)
    coupon_rate = draw(coupon_rates())
    day_count = draw(st.sampled_from(DAYCOUNT_REGISTRY.names()))
    return TermSheet(
        face_value=Decimal(100),
        coupon_rate=coupon_rate,
        frequency=frequency,
        issue_date=issue,
        maturity_date=maturity,
        day_count=day_count,
    )


@st.composite
def regular_bonds(draw: st.DrawFn) -> TermSheet:
    """A bond with no stub at all: maturity is an exact whole number of
    regular coupon periods after issue, on the clamp-free date grid."""
    issue = draw(clean_dates())
    frequency = draw(st.sampled_from(FREQUENCIES))
    months_per_period = 12 // frequency
    num_periods = draw(st.integers(min_value=1, max_value=40))
    maturity = shift_months(issue, months_per_period * num_periods)
    coupon_rate = draw(coupon_rates())
    day_count = draw(st.sampled_from(DAYCOUNT_REGISTRY.names()))
    return TermSheet(
        face_value=Decimal(100),
        coupon_rate=coupon_rate,
        frequency=frequency,
        issue_date=issue,
        maturity_date=maturity,
        day_count=day_count,
    )


def _settlement_for(draw: st.DrawFn, bond: TermSheet) -> date:
    span = (bond.maturity_date - bond.issue_date).days
    offset = draw(st.integers(min_value=0, max_value=max(span - 1, 0)))
    return bond.issue_date + timedelta(days=offset)


@st.composite
def general_bond_and_settlement(draw: st.DrawFn) -> tuple[TermSheet, date]:
    bond = draw(general_bonds())
    return bond, _settlement_for(draw, bond)
