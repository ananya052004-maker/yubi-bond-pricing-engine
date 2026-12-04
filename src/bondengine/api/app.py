"""FastAPI app: POST /price, /yield, /risk, /risk/scenarios, /explain, /batch, /zspread.

Every engine-raised `ValueError` (invalid settlement date, etc.) or
`SolverError` becomes a 400 with the engine's own message, rather than a
raw 500 - the message is already written to be clear (see reference.py,
solver.py), so there's no need to translate it.
"""

from __future__ import annotations

from dataclasses import asdict
from datetime import date
from decimal import Decimal
from typing import Literal

import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from bondengine.instruments.termsheet import TermSheet
from bondengine.pricing.batch import price_batch
from bondengine.pricing.explain import explain_price
from bondengine.pricing.reference import YieldConvention, accrued_interest, price_from_yield
from bondengine.pricing.risk import compute_risk
from bondengine.pricing.scenarios import DEFAULT_SHOCKS_BPS, compute_risk_scenarios
from bondengine.pricing.solver import SolverError, yield_from_price
from bondengine.pricing.zspread import ZeroCurve, solve_zspread

app = FastAPI(
    title="bondengine",
    description="Deterministic, high-precision bond pricing engine for Indian corporate bonds",
)

# Local-development convenience only: the server binds to 127.0.0.1, so CORS
# is the only thing stopping a page open in the same browser (e.g. a demo
# page) from calling it with fetch(). Allowing any origin here doesn't widen
# what's reachable - only this machine's own browser can reach 127.0.0.1
# regardless - it just lets that browser's JS make the call. Not meant for a
# server bound to a public address.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.get("/")
def health() -> dict[str, str]:
    return {"status": "ok", "engine": "bondengine"}


class SingleBondRequest(BaseModel):
    term_sheet: TermSheet
    settlement_date: date
    yield_rate: Decimal
    yield_convention: YieldConvention = YieldConvention.PERIODIC


class PriceResponse(BaseModel):
    clean_price: Decimal
    dirty_price: Decimal
    accrued_interest: Decimal


@app.post("/price", response_model=PriceResponse)
def price(request: SingleBondRequest) -> PriceResponse:
    try:
        result = price_from_yield(
            request.term_sheet,
            request.settlement_date,
            request.yield_rate,
            request.yield_convention,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return PriceResponse(
        clean_price=result.clean_price,
        dirty_price=result.dirty_price,
        accrued_interest=result.accrued_interest,
    )


class YieldRequest(BaseModel):
    term_sheet: TermSheet
    settlement_date: date
    target_price: Decimal
    price_type: Literal["clean", "dirty"] = "clean"
    yield_convention: YieldConvention = YieldConvention.PERIODIC


class YieldResponse(BaseModel):
    yield_rate: Decimal
    iterations: int
    converged_by: str


@app.post("/yield", response_model=YieldResponse)
def yield_endpoint(request: YieldRequest) -> YieldResponse:
    try:
        result = yield_from_price(
            request.term_sheet,
            request.settlement_date,
            request.target_price,
            request.price_type,
            request.yield_convention,
        )
    except (ValueError, SolverError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return YieldResponse(
        yield_rate=result.yield_rate,
        iterations=result.iterations,
        converged_by=result.converged_by,
    )


class RiskResponse(BaseModel):
    macaulay_duration: Decimal
    modified_duration: Decimal
    convexity: Decimal
    pv01: Decimal


@app.post("/risk", response_model=RiskResponse)
def risk(request: SingleBondRequest) -> RiskResponse:
    try:
        result = compute_risk(
            request.term_sheet,
            request.settlement_date,
            request.yield_rate,
            request.yield_convention,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return RiskResponse(
        macaulay_duration=result.macaulay_duration,
        modified_duration=result.modified_duration,
        convexity=result.convexity,
        pv01=result.pv01,
    )


class RiskScenarioRequest(BaseModel):
    term_sheet: TermSheet
    settlement_date: date
    base_yield: Decimal
    yield_convention: YieldConvention = YieldConvention.PERIODIC
    shocks_bps: list[Decimal] = Field(default_factory=lambda: list(DEFAULT_SHOCKS_BPS))


class RiskScenarioResult(BaseModel):
    yield_shock_bps: Decimal
    yield_rate: Decimal
    clean_price: Decimal
    dirty_price: Decimal
    modified_duration: Decimal
    convexity: Decimal
    pv01: Decimal


class RiskScenarioResponse(BaseModel):
    scenarios: list[RiskScenarioResult]


@app.post("/risk/scenarios", response_model=RiskScenarioResponse)
def risk_scenarios(request: RiskScenarioRequest) -> RiskScenarioResponse:
    """How price and risk change if the market yield moves - the same
    price_from_yield/compute_risk calls as /price and /risk, run once per
    requested shock (in basis points) instead of once."""
    try:
        results = compute_risk_scenarios(
            request.term_sheet,
            request.settlement_date,
            request.base_yield,
            request.yield_convention,
            tuple(request.shocks_bps),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return RiskScenarioResponse(
        scenarios=[
            RiskScenarioResult(
                yield_shock_bps=r.yield_shock_bps,
                yield_rate=r.yield_rate,
                clean_price=r.clean_price,
                dirty_price=r.dirty_price,
                modified_duration=r.modified_duration,
                convexity=r.convexity,
                pv01=r.pv01,
            )
            for r in results
        ]
    )


class ExplainLineResponse(BaseModel):
    due_date: date
    payment_date: date
    is_stub: bool
    coupon_amount: Decimal
    principal_amount: Decimal
    day_count_fraction: Decimal
    periods_from_settlement: Decimal
    discount_factor: Decimal
    present_value: Decimal


class ExplainResponse(BaseModel):
    settlement_date: date
    yield_rate: Decimal
    yield_convention: YieldConvention
    lines: list[ExplainLineResponse]
    accrued_interest: Decimal
    dirty_price: Decimal
    clean_price: Decimal


@app.post("/explain", response_model=ExplainResponse)
def explain(request: SingleBondRequest) -> ExplainResponse:
    try:
        report = explain_price(
            request.term_sheet,
            request.settlement_date,
            request.yield_rate,
            request.yield_convention,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ExplainResponse(
        settlement_date=report.settlement_date,
        yield_rate=report.yield_rate,
        yield_convention=report.yield_convention,
        lines=[ExplainLineResponse(**asdict(line)) for line in report.lines],
        accrued_interest=report.accrued_interest,
        dirty_price=report.dirty_price,
        clean_price=report.clean_price,
    )


class BatchItem(BaseModel):
    term_sheet: TermSheet
    settlement_date: date
    yield_rate: Decimal


class BatchRequest(BaseModel):
    items: list[BatchItem]
    yield_convention: YieldConvention = YieldConvention.PERIODIC


class BatchResultItem(BaseModel):
    clean_price: Decimal
    dirty_price: Decimal
    accrued_interest: Decimal


class BatchResponse(BaseModel):
    results: list[BatchResultItem]


@app.post("/batch", response_model=BatchResponse)
def batch(request: BatchRequest) -> BatchResponse:
    bonds = [item.term_sheet for item in request.items]
    settlements = [item.settlement_date for item in request.items]
    yield_rates = np.asarray([float(item.yield_rate) for item in request.items])
    try:
        result = price_batch(bonds, settlements, yield_rates, request.yield_convention)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return BatchResponse(
        results=[
            BatchResultItem(
                clean_price=Decimal(repr(float(clean))),
                dirty_price=Decimal(repr(float(dirty))),
                accrued_interest=Decimal(repr(float(accrued))),
            )
            for clean, dirty, accrued in zip(
                result.clean_price, result.dirty_price, result.accrued_interest, strict=True
            )
        ]
    )


class CurvePoint(BaseModel):
    tenor_years: Decimal
    rate: Decimal


class ZSpreadRequest(BaseModel):
    term_sheet: TermSheet
    settlement_date: date
    curve: list[CurvePoint]
    target_price: Decimal
    price_type: Literal["clean", "dirty"] = "clean"


class ZSpreadResponse(BaseModel):
    zspread: Decimal


@app.post("/zspread", response_model=ZSpreadResponse)
def zspread(request: ZSpreadRequest) -> ZSpreadResponse:
    try:
        curve = ZeroCurve(points=tuple((point.tenor_years, point.rate) for point in request.curve))
        target_dirty = request.target_price
        if request.price_type == "clean":
            target_dirty += accrued_interest(request.term_sheet, request.settlement_date)
        spread = solve_zspread(request.term_sheet, request.settlement_date, curve, target_dirty)
    except (ValueError, SolverError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ZSpreadResponse(zspread=spread)
