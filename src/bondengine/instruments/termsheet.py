"""Pydantic TermSheet model.

Face, coupon, frequency, dates, conventions. Call/put/step-up/amortisation
schedules are stretch fields (Phase 9) — present but unused until then.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from bondengine.conventions.business_day import BUSINESS_DAY_REGISTRY
from bondengine.conventions.daycount import DAYCOUNT_REGISTRY


class TermSheet(BaseModel):
    """An immutable description of a fixed-rate Indian corporate bond.

    `settlement after maturity` is deliberately not validated here: a term
    sheet alone has no settlement date to check. That check lives where a
    settlement date is actually consumed (the reference pricer, Phase 3).
    """

    model_config = ConfigDict(frozen=True)

    face_value: Decimal = Field(gt=0)
    coupon_rate: Decimal = Field(ge=0, description="annual coupon rate, e.g. 0.075 for 7.5%")
    frequency: int = Field(gt=0, description="coupon payments per year")
    issue_date: date
    maturity_date: date
    first_coupon_date: date | None = Field(
        default=None, description="explicit due date of the first coupon, for an odd first period"
    )
    front_stub: Literal["short", "long"] = "short"
    day_count: str = "ACT_ACT_INDIA"
    business_day_convention: str = "MODIFIED_FOLLOWING"
    calendar_name: str = "india_nse"

    @model_validator(mode="after")
    def _check_dates_and_conventions(self) -> TermSheet:
        if self.maturity_date <= self.issue_date:
            raise ValueError(
                f"maturity_date ({self.maturity_date}) must be after issue_date ({self.issue_date})"
            )
        if 12 % self.frequency != 0:
            raise ValueError(f"frequency {self.frequency} must evenly divide 12 months")
        if self.first_coupon_date is not None and not (
            self.issue_date < self.first_coupon_date <= self.maturity_date
        ):
            raise ValueError(
                f"first_coupon_date ({self.first_coupon_date}) must be strictly after "
                f"issue_date ({self.issue_date}) and on or before maturity_date "
                f"({self.maturity_date})"
            )
        if self.day_count.upper() not in DAYCOUNT_REGISTRY.names():
            raise ValueError(
                f"unknown day_count '{self.day_count}'; available: {DAYCOUNT_REGISTRY.names()}"
            )
        if self.business_day_convention.upper() not in BUSINESS_DAY_REGISTRY.names():
            raise ValueError(
                f"unknown business_day_convention '{self.business_day_convention}'; "
                f"available: {BUSINESS_DAY_REGISTRY.names()}"
            )
        return self
