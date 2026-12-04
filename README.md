# bondengine

Deterministic, high-precision bond pricing engine for Indian corporate bonds
(Yubi campus challenge, Problem 1).

Given a bond's term sheet, a settlement date, and either a yield or a price,
the engine returns clean/dirty price, accrued interest, a yield solved from
price, risk measures (duration, convexity, PV01), and a full per-cash-flow
explanation of how the price was built.

## Live showcase

An interactive, non-graded walkthrough of this engine &mdash; architecture,
a live calculator with a day-count convention picker, an upload-your-own-bonds
panel, and a step-by-step "how this price was computed" breakdown:
**<https://claude.ai/artifact/J6v89tme1TzexN1PcnAi6T>**

This page is not part of the graded submission; see
["Status and known limitations"](#status-and-known-limitations) below for
what's actually in scope.

## Architecture

```mermaid
flowchart LR
    TS["TermSheet\n(Pydantic)"] --> SG["ScheduleGenerator\n(due dates + payment dates)"]
    SG --> CF["CashflowBuilder"]
    CF --> RP["ReferencePricer\n(Decimal, prec=34)"]
    RP --> PR["price / accrued"]
    RP --> SV["Solver\n(yield from price)"]
    RP --> RK["Risk\n(duration, convexity, PV01)"]
    RP --> EX["Explain\n(per-cash-flow breakdown)"]
    CF --> BP["BatchPricer\n(NumPy float64)"]
    BP -. "parity tested vs" .-> RP

    PR --> CLI["CLI"]
    SV --> CLI
    RK --> CLI
    EX --> CLI
    PR --> API["FastAPI"]
    SV --> API
    RK --> API
    EX --> API
    BP --> API
```

Conventions (day-count, business-day, business calendars) are **registries**:
a name (e.g. `"ACT_ACT_INDIA"`) looks up a small, independent implementation.
Adding a convention never touches the schedule generator, pricer, or
anything else that consumes it — see [Adding a convention](#adding-a-convention)
below.

### Why two pricing engines

`pricing/reference.py` (Decimal, 34-digit precision) is the source of truth.
`pricing/batch.py` (NumPy float64) exists purely for throughput when pricing
many bonds at once, and is checked against the reference engine on 5,000
random bonds (`tests/parity/test_batch_parity.py`, tolerance 1e-8 per 100
face value). The two engines compute the discounting formula the same way;
only the arithmetic precision and vectorisation differ.

### Why two schedules

Since SEBI's May 2025 RFQ circular, **yield-to-price uses the unadjusted
scheduled due dates**, while actual cash moves on business-day-adjusted
payment dates. `schedule/generator.py` always returns both together, so
pricing code can never accidentally use the wrong one.

### Package layout

```
src/bondengine/
├── conventions/   day-count & business-day registries (daycount.py, business_day.py, registry.py)
├── calendars/     HolidayCalendar, loaded from data/holidays/*.json
├── instruments/   TermSheet (Pydantic model + validation)
├── schedule/      backward schedule generation, stub handling
├── pricing/       cashflows, reference pricer, solver, risk, scenarios, explain, batch, benchmark, zspread
├── api/           FastAPI app
└── cli.py         `python -m bondengine.cli {hello,demo,price,bench}`
```

## Quickstart

```
make run      # docker build + run `demo` end-to-end on data/sample_bonds.json
make test     # pytest (unit + Hypothesis invariants + edge cases + QuantLib/golden/batch parity), via uv
make lint     # ruff check + ruff format --check + mypy --strict, via uv
make bench    # latency (p50/p95/p99) + batch throughput, writes bench/results.json
make validate # pricing validation report vs. QuantLib + batch-vs-reference, writes docs/VALIDATION_REPORT.md
make api      # uvicorn, FastAPI docs at /docs
```

CLI directly (any `bondengine.cli` subcommand also works as `docker run --rm
bondengine:latest <subcommand>` once the image is built, since the container's
`ENTRYPOINT` is the CLI itself):

```
uv run python -m bondengine.cli demo
uv run python -m bondengine.cli price --coupon-rate 0.08 --frequency 2 \
    --issue-date 2024-01-15 --maturity-date 2027-01-15 \
    --settlement-date 2024-06-01 --yield-rate 0.085
uv run python -m bondengine.cli bench
```

API, once `make api` is running:

```
curl -s localhost:8000/price -X POST -H 'content-type: application/json' -d '{
  "term_sheet": {"face_value": "100", "coupon_rate": "0.08", "frequency": 2,
                  "issue_date": "2024-01-15", "maturity_date": "2027-01-15"},
  "settlement_date": "2024-06-01", "yield_rate": "0.085"
}'
```

## Test summary

Run fresh on this machine right before writing this section (not copied
from an earlier run — re-run `make test` yourself to reproduce):

```
Unit tests (schedule, conventions, pricer, solver, risk, API, ...): Passed
Hypothesis property-based invariants:                               Passed
Edge-case tests (leap years, stubs, holidays, invalid inputs, ...):  Passed
Batch-vs-reference parity (5,000 random bonds, tolerance 1e-8):      Passed
QuantLib external parity (scope below):                              Passed
Hand-derived golden tests (independent closed-form values):          Passed
Docker smoke test:                                                   NOT RUN - no Docker on this machine (see below)
--------------------------------------------------------------------------
166 tests, 0 failures
```

The QuantLib comparison's exact scope (which conventions, how many bonds,
the measured differences) is in
[docs/VALIDATION_REPORT.md](docs/VALIDATION_REPORT.md), regenerated by
`make validate` — it deliberately states what wasn't checked (ACT_ACT_INDIA
has no QuantLib equivalent) rather than implying universal parity.

## Adding a convention

Example: a hypothetical `ACT_364` day count is a complete, self-contained
addition:

```python
# src/bondengine/conventions/daycount.py
class Actual364:
    def fraction(self, start, end, context=None):
        return Decimal(_actual_days(start, end)) / Decimal(364)

DAYCOUNT_REGISTRY.register("ACT_364", Actual364())
```

Nothing else changes: the schedule generator, cashflow builder, reference
pricer, batch engine, CLI, and API all resolve conventions by name through
the registry, so a new convention is immediately usable everywhere a
`TermSheet.day_count` string is accepted. Business-day conventions and
calendars follow the identical pattern (`conventions/business_day.py`,
`calendars/calendar.py`).

## Status and known limitations

**Before relying on this for the live submission:** Docker has not been
available on the machine this was developed on, so the Dockerfile (and
therefore `make run`) has never actually been built or run — see the
warning at the top of the `Dockerfile` and the matching entry in
`docs/AI_AUDIT.md` (Phase 11). Build it and confirm `docker run --rm
bondengine:latest` runs the demo successfully before the deadline.

This project is built phase by phase with every non-obvious decision logged
as it was made, and every real bug caught during development logged
honestly:

- [docs/DECISIONS.md](docs/DECISIONS.md) — the running design log, including
  every `TODO-VERIFY` item (things assumed rather than confirmed against a
  primary regulatory source — e.g. the sample NSE holiday calendars are
  placeholders, not the official list).
- [docs/AI_AUDIT.md](docs/AI_AUDIT.md) — every real bug this project's AI
  assistance introduced or caught, with how it was found and fixed.

One stretch feature is implemented: **Z-spread over a benchmark zero
curve** (`src/bondengine/pricing/zspread.py`, `POST /zspread`) — the
constant spread over a curve's own shape that reprices a bond to its
market price, a genuine relative-value measure beyond a single flat
yield. The rest (callable/putable yield-to-worst, step-up coupons,
amortising principal, a Streamlit UI) are out of scope for this
submission — see `src/bondengine/pricing/callable.py`.
