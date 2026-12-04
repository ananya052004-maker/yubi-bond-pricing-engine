"""Price the same bond with QuantLib, as an external oracle.

QuantLib's `InterestRate(rate, dayCounter, Compounded, frequency)` ties
*discounting* directly to `dayCounter`'s year-fractions per cash flow.
Our engine deliberately ties discounting to coupon frequency alone
(every regular period is exactly 1/frequency year for discounting,
regardless of day count) - this is what makes the par-price invariant
hold exactly for every day-count convention, not just ACT_ACT_ICMA (see
docs/DECISIONS.md, Phase 7). The two models are mathematically identical
for ACT_ACT_ICMA specifically (its fraction() is defined relative to the
period, so "1/frequency year per regular period" and "this day count's
year-fraction per regular period" are the same number) - so that is the
only convention this module uses for full clean/dirty *price* parity.
For the other conventions, only accrued interest is compared, since that
genuinely is the same formula either way.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import QuantLib as ql

FREQUENCY_TO_QL = {
    1: ql.Annual,
    2: ql.Semiannual,
    3: ql.EveryFourthMonth,
    4: ql.Quarterly,
    6: ql.Bimonthly,
    12: ql.Monthly,
}


def _ql_date(d: date) -> ql.Date:
    return ql.Date(d.day, d.month, d.year)


@dataclass(frozen=True, slots=True)
class QuantLibPrice:
    clean_price: float
    dirty_price: float
    accrued_interest: float


def _build_schedule(issue: date, maturity: date, frequency: int) -> ql.Schedule:
    return ql.Schedule(
        _ql_date(issue),
        _ql_date(maturity),
        ql.Period(FREQUENCY_TO_QL[frequency]),
        ql.NullCalendar(),
        ql.Unadjusted,
        ql.Unadjusted,
        ql.DateGeneration.Backward,
        False,
    )


def price_with_quantlib_act_act_icma(
    issue: date,
    maturity: date,
    frequency: int,
    coupon_rate: Decimal,
    settlement: date,
    yield_rate: Decimal,
) -> QuantLibPrice:
    """Full clean/dirty/accrued, for the one convention where our model
    and QuantLib's agree exactly on both discounting and accrual."""
    schedule = _build_schedule(issue, maturity, frequency)
    day_counter = ql.ActualActual(ql.ActualActual.ISMA, schedule)
    bond = ql.FixedRateBond(0, 100.0, schedule, [float(coupon_rate)], day_counter)
    interest_rate = ql.InterestRate(
        float(yield_rate), day_counter, ql.Compounded, FREQUENCY_TO_QL[frequency]
    )
    settlement_ql = _ql_date(settlement)
    clean = ql.BondFunctions.cleanPrice(bond, interest_rate, settlement_ql)
    accrued = ql.BondFunctions.accruedAmount(bond, settlement_ql)
    return QuantLibPrice(clean_price=clean, dirty_price=clean + accrued, accrued_interest=accrued)


_FIXED_BASIS_DAY_COUNTERS = {
    "ACT_365F": ql.Actual365Fixed(),
    "ACT_360": ql.Actual360(),
    "THIRTY_360": ql.Thirty360(ql.Thirty360.USA),
}


def accrued_with_quantlib_fixed_basis(
    issue: date,
    maturity: date,
    frequency: int,
    coupon_rate: Decimal,
    settlement: date,
    day_count_name: str,
) -> float:
    """Accrued interest only, for a day count independent of frequency
    (ACT_365F, ACT_360, THIRTY_360) - this genuinely is the same formula
    in both engines (direct coupon_rate * yearFraction * 100), unlike the
    full price (see module docstring)."""
    schedule = _build_schedule(issue, maturity, frequency)
    day_counter = _FIXED_BASIS_DAY_COUNTERS[day_count_name]
    bond = ql.FixedRateBond(0, 100.0, schedule, [float(coupon_rate)], day_counter)
    return ql.BondFunctions.accruedAmount(bond, _ql_date(settlement))
