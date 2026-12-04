"""Per-cash-flow price breakdown ("why this price").

Formats `reference.discount_cashflows` line by line; it does not
recompute anything, so an explain report and its price can never
disagree.
"""

from __future__ import annotations

import decimal
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from bondengine import DECIMAL_CONTEXT
from bondengine.instruments.termsheet import TermSheet
from bondengine.pricing.reference import (
    DiscountedCashflow,
    YieldConvention,
    accrued_interest,
    build_schedule,
    discount_cashflows,
)


@dataclass(frozen=True, slots=True)
class ExplainLine:
    due_date: date
    payment_date: date
    is_stub: bool
    coupon_amount: Decimal
    principal_amount: Decimal
    day_count_fraction: Decimal
    periods_from_settlement: Decimal
    discount_factor: Decimal
    present_value: Decimal

    @classmethod
    def from_discounted_cashflow(cls, dc: DiscountedCashflow) -> ExplainLine:
        return cls(
            due_date=dc.period.period_end_due,
            payment_date=dc.period.payment_date,
            is_stub=dc.period.is_stub,
            coupon_amount=dc.cashflow.coupon_amount,
            principal_amount=dc.cashflow.principal_amount,
            day_count_fraction=dc.period_day_count_fraction,
            periods_from_settlement=dc.periods_from_settlement,
            discount_factor=dc.discount_factor,
            present_value=dc.present_value,
        )


@dataclass(frozen=True, slots=True)
class ExplainReport:
    """`dirty_price`/`clean_price` are plain fields, computed once inside
    `explain_price`'s explicit Decimal context, not properties recomputed
    on access — a property would silently re-sum under whatever Decimal
    context happens to be active when a caller reads it later, which is
    not necessarily `DECIMAL_CONTEXT` (see docs/AI_AUDIT.md).
    """

    settlement_date: date
    yield_rate: Decimal
    yield_convention: YieldConvention
    lines: tuple[ExplainLine, ...]
    accrued_interest: Decimal
    dirty_price: Decimal
    clean_price: Decimal


def explain_price(
    term_sheet: TermSheet,
    settlement_date: date,
    yield_rate: Decimal,
    yield_convention: YieldConvention = YieldConvention.PERIODIC,
) -> ExplainReport:
    with decimal.localcontext(DECIMAL_CONTEXT):
        schedule = build_schedule(term_sheet)
        discounted = discount_cashflows(
            term_sheet, settlement_date, yield_rate, yield_convention, schedule
        )
        lines = tuple(ExplainLine.from_discounted_cashflow(dc) for dc in discounted)
        accrued = accrued_interest(term_sheet, settlement_date, schedule)
        dirty_price = sum((line.present_value for line in lines), start=Decimal(0))
        clean_price = dirty_price - accrued
        return ExplainReport(
            settlement_date=settlement_date,
            yield_rate=yield_rate,
            yield_convention=yield_convention,
            lines=lines,
            accrued_interest=accrued,
            dirty_price=dirty_price,
            clean_price=clean_price,
        )
