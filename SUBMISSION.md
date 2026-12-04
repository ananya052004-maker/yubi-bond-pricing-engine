Submission Header: Problem 1 – High-Precision Bond Pricing Engine
Candidate Name: [FILL IN — your name]
Institution & Roll Identifier: [FILL IN — institution and roll/registration number]
GitHub Repository Link: [FILL IN — public repo URL]
Target Commit Hash: [FILL IN — `git rev-parse HEAD` just before submitting]

## 1. Problem Definition

Build a deterministic pricing engine for Indian corporate bonds: given a
term sheet, settlement date, and a yield or price, compute clean/dirty
price, accrued interest, a solved yield, risk measures (duration,
convexity, PV01), and a full cash-flow explanation — correct under SEBI's
Actual/Actual day-count rule and the post-2025 RFQ convention that prices
off unadjusted due dates while cash settles on business-day-adjusted ones.

## 2. Solution Approach

A user supplies a `TermSheet` (face value, coupon, frequency, dates,
conventions) plus a settlement date and either a yield or a price. The
engine generates the coupon schedule backward from maturity (handling
short/long stub periods), builds each period's cash flow, and discounts
with an exact `decimal.Decimal` reference pricer (34-digit precision,
rounded only at the output boundary). A yield target is solved with a
safeguarded Newton–bisection hybrid, guaranteed to converge since price is
strictly monotonic in yield. The key trade-off: discounting is tied to
coupon frequency, not to whichever day-count convention governs accrued
interest — this is what keeps the par-price identity (coupon = yield ⇒
price = 100) exact for every convention, confirmed against QuantLib as an
external oracle on the one convention (ACT/ACT ICMA) where both
discounting models coincide exactly.

## 3. User Interface Design

A CLI (`demo`, `price`, `bench`) and a FastAPI service (`/price`, `/yield`,
`/risk`, `/explain`, `/batch`) share the same engine. `/explain` and
`cli.py demo` both return a line-by-line breakdown — due date, payment
date, day-count fraction, discount factor, present value — for every
remaining cash flow, so a price is never a black box.

## 4. System Architecture & Technical Approach

Conventions (day-count, business-day, calendars) are small, independent
classes behind name-based registries — adding one is ~10 lines and touches
nothing else. The schedule generator always returns both unadjusted due
dates and adjusted payment dates together, so the two can never drift
apart. `reference.py`'s `discount_cashflows` is the single engine both the
price and the explain report read from, so they cannot disagree. A
separate NumPy float64 batch engine (`batch.py`) reprices many bonds at
once for throughput, split into a one-time Decimal schedule-build stage and
a repeatable vectorised discounting stage, checked against the reference
engine on 5,000 random bonds (tolerance 1e-8/100 face). A Z-spread solver
(`zspread.py`, `/zspread`) reprices against a benchmark curve's shape,
reusing the same safeguarded Newton pattern for the root-find.

## 5. Invariants, Concurrency & Edge Conditions

Hypothesis property tests (derandomized, reproducible) prove: price↔yield
round-trips to 1e-10; price strictly decreases as yield rises; dirty =
clean + accrued exactly; sum of cash-flow PVs = dirty price exactly;
convexity > 0; Macaulay duration ≤ time to maturity, and equals it exactly
for a zero-coupon bond; analytic duration agrees with bump-and-reprice;
identical input gives identical output. Dedicated edge-case tests cover
zero-coupon bonds, settlement on/adjacent to coupon dates, 29 Feb inside an
accrual period, coupon dates on holidays, odd first coupons, month-end
30/360 maturities, negative and 200% yields, and invalid term sheets
rejected with clear errors. The engine is single-process and stateless
(no shared mutable state beyond an explicitly-scoped Decimal context), so
concurrency reduces to running independent pricing calls in parallel.

## 6. Empirical Benchmarks & Performance Metrics

Measured on macOS-15.5-arm64 (Apple Silicon, 10 CPUs), Python 3.12.12,
NumPy 2.5.5 (`bench/results.json`, reproducible via `make bench`):
reference-engine single-bond pricing latency is p50 ≈ 453µs, p95 ≈ 479µs,
p99 ≈ 525µs (n=2000). The NumPy batch engine reprices 1,000 bonds in
≈2.0ms (≈501k bonds/sec), 10,000 in ≈24ms (≈414k bonds/sec), and 100,000 in
≈351ms (≈285k bonds/sec) — throughput per bond falls somewhat at larger
batch sizes from memory bandwidth on the wider matrices, not from any
algorithmic change.

## 7. Trade-Off Analysis & Scalability Limits

At 10× today's load, the Decimal engine (~450µs/call) bottlenecks
single-bond latency; the NumPy batch path already scales near-linearly and
would absorb most growth by batching requests before discounting. The
batch engine's schedule-construction stage (Decimal, per-bond, not
vectorised) is the next ceiling — remediation is caching each bond's
schedule/cashflow matrix and re-running only the cheap vectorised
discounting stage per new scenario, already supported via
`build_batch_matrices`/`price_from_matrices`.

## 8. AI Assistance Audit Log

Built with Claude Code (Anthropic), phase by phase, with every real bug it
introduced logged honestly in `docs/AI_AUDIT.md` rather than only the
successes. The most significant: accrued interest initially used a
period-length ratio formula that happened to be correct for ACT/ACT ICMA
but silently wrong for every other day-count convention — caught only when
building the QuantLib parity test and comparing accrued interest directly,
then fixed to match the standard direct year-fraction formula and
reverified against QuantLib to float64 precision.
