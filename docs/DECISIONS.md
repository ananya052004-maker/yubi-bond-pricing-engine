# Design decisions

Running log of non-obvious choices: what we decided, what we considered
instead, and why. `TODO-VERIFY` marks anything that depends on a regulatory
or market-convention fact we have not independently confirmed against a
primary source — these must all be resolved or explicitly listed as
assumptions before final submission (Phase 11).

## Phase 0

### Python / dependency pinning
- **Decision:** Python 3.12.12 exactly (`requires-python = "==3.12.12"`, and
  the same patch version as the Docker base image), managed by `uv` with
  `pyproject.toml` + `uv.lock`. Runtime deps pinned with `==`; dev/test deps
  (pytest, hypothesis, pytest-benchmark, ruff, mypy, httpx, QuantLib) are a
  separate `dependency-groups.dev` group, so the Docker runtime image never
  needs them installed.
- **Alternative considered:** a floor constraint (`>=3.12`). Rejected: the
  challenge requires strict pinning and byte-for-byte determinism; even a
  patch-level Python upgrade can change floating-point/library behaviour.

### Explicit Decimal context, not the global default
- **Decision:** `bondengine.DECIMAL_CONTEXT = decimal.Context(prec=34,
  rounding=ROUND_HALF_EVEN)` is a plain `Context` object, not something we
  push onto `decimal.getcontext()` at import time. Pricing code is expected
  to enter it explicitly with `with decimal.localcontext(DECIMAL_CONTEXT):`
  around a computation and round/quantise only at the output boundary.
- **Why:** mutating the global default context is process-wide, hidden
  global state that would silently affect any other Decimal arithmetic
  (including in test code or dependencies) that happens to run in the same
  process. An explicit, passed-around context keeps the "no hidden global
  state" rule honest while still giving us the one shared piece of state the
  brief explicitly allows.
- `TODO-VERIFY`: precision 34 and ROUND_HALF_EVEN are sensible, conservative
  defaults (34 comfortably exceeds IEEE 754 decimal128's 34 digits; banker's
  rounding avoids systematic bias) but are not something the challenge brief
  mandates a specific value for. Flagging so you can confirm there's no
  house convention expected (e.g. ROUND_HALF_UP, which some Indian market
  conventions use for rupee rounding).

### Docker base image pinned to exact digest, not just tag
- **Decision:** `Dockerfile` pins both `python:3.12.12-slim-bookworm` and
  `ghcr.io/astral-sh/uv:0.9.5` to their exact `@sha256` manifest digests,
  not just the mutable tag, so a build can never silently pick up a
  republished image under the same tag.
- Verified before submission: Docker was unavailable on the machine this
  was written on through Phase 10 (hence the tag-only pin originally).
  Once Docker was set up (via `colima`), both digests were read with
  `docker pull <tag>` + `docker inspect --format
  '{{index .RepoDigests 0}}' <tag>`, and a full `docker build --no-cache`
  was re-run against the digest-pinned Dockerfile to confirm it still
  builds and runs identically.

### `make run` scope, finalized in Phase 8
- **Decision (supersedes the Phase 0 placeholder):** `make run` builds
  the image and runs the container, whose default `CMD` is `python -m
  bondengine.cli demo` — it prices every bond in `data/sample_bonds.json`
  and prints one full explain breakdown, end-to-end, on sample data,
  inside Docker. Because the `ENTRYPOINT` is the CLI itself, any other
  subcommand also works directly against the built image, e.g. `docker
  run --rm bondengine:latest bench` or `... price --coupon-rate 0.08 ...`.
- **Why `demo` and not `demo` + `test` + `bench` chained together in one
  container run:** the brief's own stack section puts `pytest`,
  `hypothesis`, and `pytest-benchmark` in the test/dev tooling, separate
  from the runtime stack - and Phase 0 deliberately keeps the Docker
  *runtime* image dependency-minimal (`--no-dev`, so the shipped image
  never installs test tooling at all). Running the test suite would
  require a different image (or installing dev dependencies into the
  runtime one, undoing that minimality) for no benefit: `make test` and
  `make bench` already run the exact same source against the exact same
  pinned dependency versions via `uv`, just on the host instead of
  inside a container, which is enough to prove correctness and is what
  CI/graders actually need to see pass. `make run`'s job, in this
  design, is specifically to prove the *shippable artifact* builds and
  demonstrates the product end-to-end - not to also be the test runner.

### Yield convention default
- Two yield conventions will be supported (`periodic`, street-convention
  compounding at coupon frequency; `annual_effective`, XIRR-style). Which one
  is the *default* for Indian corporate bonds is `TODO-VERIFY` — to be
  resolved in Phase 3 when the reference pricer is built, with the
  alternative explicitly left available via configuration either way.

## Phase 1

### Uniform `fraction(start, end, context)` signature for every day-count
- **Decision:** all five day-count conventions implement the same
  `DayCount` protocol, `fraction(start, end, context=None) -> Decimal`, even
  though only `ACT_ACT_ICMA` actually needs `context` (the coupon period's
  bounds and frequency, via `DayCountContext`).
- **Why:** the registry has to be able to hold every convention
  interchangeably. Giving `ACT_ACT_ICMA` a different signature would mean
  call sites needing to know which convention they have before calling it,
  defeating the point of a registry. Conventions that don't need the extra
  context just ignore the parameter; `ACT_ACT_ICMA` raises a clear
  `ValueError` if it's called without one, instead of silently misbehaving.

### ACT_ACT_INDIA implemented as a single Feb-29 presence check, not full ISDA
- **Decision:** `ActualActualIndia.fraction` computes actual days elapsed,
  divided by 366 if the date range contains a 29 February and 365 otherwise
  — a single denominator for the whole range, not the ISDA Actual/Actual
  algorithm (which attributes each day in the range to its own calendar
  year's length and sums the fractions).
- **Why:** this is the literal reading of the brief's description of the
  2022 SEBI clarification ("if 29 Feb falls inside the period, the year
  counts as 366 days"). For a bond coupon period (at most ~1 year, ~1
  possible Feb 29), the two algorithms agree; `TODO-VERIFY`: confirm this
  against the actual SEBI circular text, especially if this convention is
  ever applied to a range spanning more than one calendar year boundary.

### THIRTY_360 variant chosen: 30/360 US (Bond Basis)
- **Decision:** `d1==31 -> d1=30`, then `d2==31 and d1==30 -> d2=30`; no
  end-of-month-in-February special case.
- **Why:** it's the most common 30/360 variant and keeps the implementation
  small. `TODO-VERIFY`: other variants (30E/360, 30E+/360) exist and differ
  at month-end; this convention is registered for completeness/pluggability
  — ACT_ACT_INDIA is the one that actually governs Indian corporate bonds.

### Holiday calendars loaded as one JSON file per calendar per year
- **Decision:** `data/holidays/<name>_<year>.json`; `load_calendar(name,
  dir)` globs `<name>_*.json`, merges all the holiday dates, and requires
  every file to agree on `weekend`. The sample `india_nse_2024/2025/2026.json`
  files contain only a handful of fixed-date national holidays (Republic
  Day, Independence Day, Gandhi Jayanti, Christmas).
- **Why file-per-year:** adding a year is "drop in a new JSON file", never
  touching code — keeps holiday data as pure input, per the brief.
- `TODO-VERIFY`: these sample files are explicitly **not** the official NSE
  trading holiday list (no movable holidays — Holi, Diwali, Eid, Good
  Friday, etc. — are included, since their dates need an authoritative
  source, not memory). Each file's `_source` field says so. **Action before
  submission:** replace with the real NSE circular's holiday list for each
  year the demo/tests actually use.

### Business-day adjustment implemented as plain forward/backward date walks
- **Decision:** `Following`/`Preceding` just step one day at a time until
  `calendar.is_business_day()` is true; `ModifiedFollowing` runs `Following`
  and falls back to `Preceding` only if that crossed into the next month.
- **Why:** correctness and readability over cleverness — a calendar with a
  multi-week holiday block would make this loop slow, but real trading
  calendars are never like that, so a day-at-a-time walk is simple, obviously
  correct, and plenty fast for a bond's actual schedule.

## Phase 2

### Schedule is generated backward from maturity by fixed month-steps
- **Decision:** `generate_schedule` always starts at `maturity_date` and
  steps backward by `12/frequency` months (via `shift_months`, which
  clamps to the shifted month's last day) until it reaches `issue_date`
  (or an explicit `first_coupon_date`). The front period absorbs whatever
  is left over as a stub.
- **Why backward, not forward:** maturity is the one date every bond
  anchors to exactly (it's never itself a stub); generating forward from
  issue would instead put the irregular period at the *back*, which is
  not how real bonds are conventionally structured, and would make the
  common case (regular periods, short front stub) the one requiring
  special-casing instead of falling out for free.
- **`is_stub` definition:** a period `[start, end]` is a stub iff
  `shift_months(end, -months_per_period) != start`. Because every
  interior due date was produced by exactly that backward shift from the
  next one, this is automatically `False` for every regular interior
  period and only needs to actually check anything at the front (and at
  an explicit `first_coupon_date`, where the caller can deliberately
  create an irregular period anywhere).
- **`shift_months` is not perfectly invertible** at month ends (31 Mar
  back 1 month -> 28/29 Feb; forward again -> 28/29 Mar, not 31 Mar). This
  is intentional and tested (`test_month_end_leap_day_maturity_is_flagged_as_a_stub`):
  a bond maturing 29 Feb with issue 31 Aug the prior year gets correctly
  flagged as a stub rather than silently treated as a clean 6-month
  period, since the two dates are not exactly one regular step apart in
  the real calendar.

### Schedule generator takes resolved objects, not convention names
- **Decision:** `generate_schedule` takes a `HolidayCalendar` and a
  `BusinessDayConvention` instance directly, not `calendar_name` /
  `business_day_convention` strings off a `TermSheet`.
- **Why:** keeps `schedule/generator.py` decoupled from the registries —
  it doesn't need to know registries exist. Resolving a `TermSheet`'s
  convention names into concrete objects is the caller's job (the
  reference pricer, Phase 3), which is also where a resolution failure
  would be caught anyway (`TermSheet` validation already rejects unknown
  convention names at construction time).

### `settlement after maturity` is validated in Phase 3, not here
- Neither `TermSheet` nor `generate_schedule` take a settlement date, so
  neither can check it against maturity. This check is deferred to the
  reference pricer (Phase 3), the first place a settlement date actually
  exists — noted here so it isn't forgotten.

## Phase 3

### Pricing is always per 100 face value, regardless of `TermSheet.face_value`
- **Decision:** `build_cashflows` computes every coupon/principal amount
  from `coupon_rate` and `frequency` directly against a par value of 100
  (`PAR = Decimal(100)`), never scaling by `TermSheet.face_value`.
- **Why:** this is universal bond-market convention — prices and yields
  are always quoted per 100 of face value regardless of a specific
  bond's actual face value or an investor's holding size, and the brief
  requires "price, dirty price and yield... per ₹100 face value." Keeping
  `face_value` on `TermSheet` but unused by pricing is intentional: it is
  descriptive (useful later for computing an actual rupee amount for a
  specific holding) but is not a pricing input today — worth calling out
  explicitly so it doesn't look like an oversight.

### Regular coupons are a fixed amount; only a stub period is prorated
- **Decision:** `build_cashflows` gives every *regular* period the exact
  same amount, `coupon_rate/frequency * 100`. Only a period flagged
  `is_stub` gets a different, prorated amount: `coupon_rate * 100 *
  day_count.fraction(period_start, period_end)`.
- **Why:** the textbook par-pricing identity (coupon rate == yield =>
  clean price == 100 exactly) only holds when every regular coupon is
  identical; proving that identity is one of the required invariants
  (Phase 5). Prorating *every* period by its own actual day count would
  make regular coupons vary by a few actual days period to period (e.g.
  181 vs 184 actual days in different semiannual periods under
  ACT_365F), breaking that identity by a tiny but nonzero amount. Real
  market practice agrees: regular coupon amounts are fixed at issuance;
  only genuinely irregular (stub) periods get a prorated amount.
- **Caveat, logged honestly:** this means the par identity is only
  guaranteed exact when no stub period is involved in the remaining
  cash flows being priced (i.e., settlement is on or after the end of
  any front stub). The Phase 5 Hypothesis strategy for the par invariant
  needs to account for this rather than assume it holds unconditionally.

### Accrued interest and discounting share one "periods from settlement" axis
- **Decision:** both `accrued_interest()` and `discount_cashflows()` work
  from the same two quantities for the period containing settlement —
  `elapsed = day_count.fraction(period_start, settlement, ctx)` and
  `full = day_count.fraction(period_start, period_end, ctx)` — and the
  same derived `periods_from_settlement` count (`(1 - elapsed/full) +
  offset` for the `offset`-th remaining period). The yield convention
  only changes how that count is turned into a discount factor:
  `(1+y/f)^-n` for `periodic`, `(1+y)^-(n/f)` for `annual_effective`.
- **Why:** a single shared quantity, reused everywhere, is the only way
  to guarantee AI and discounting can't silently disagree about what
  "elapsed" means for a given day-count convention — which matters
  because the ratio form makes the AI formula convention-agnostic (the
  period-length denominator cancels for ACT_ACT_ICMA and ACT_ACT_INDIA
  alike), at the cost of a known, documented distortion for
  ACT_ACT_INDIA specifically: if settlement falls before a 29 Feb that is
  still inside the period, `elapsed` and `full` can disagree on whether
  the range they each cover contains that 29 Feb, giving a ratio that is
  not exactly `days_elapsed/days_in_period`. `TODO-VERIFY`: this is an
  edge case of an edge case (a period straddling 29 Feb, with settlement
  on the near side of it) and is left as a documented simplification
  rather than solved exactly.
  (**Note:** superseded for accrued interest specifically by the Phase 7
  entry "Accrued interest uses direct multiplication, not a period-length
  ratio" below — `accrued_interest()` no longer uses this ratio at all.
  The shared-axis design is still exactly how `discount_cashflows()`
  computes its discounting exponent.)

### `explain_price` and `price_from_yield` compute through one shared engine
- **Decision:** `reference.discount_cashflows()` is the only place that
  builds a schedule, builds cashflows, and discounts them; both
  `price_from_yield()` (reference.py) and `explain_price()` (explain.py)
  call it and read off what they need, rather than each having their own
  copy of the pricing loop.
- **Why:** this directly serves the "sum of cash-flow PVs == dirty price"
  invariant — with two independent implementations, that invariant would
  really be testing whether two pieces of code happen to agree, not
  whether the price is correct. With one shared engine, the invariant is
  closer to a tautology by construction, and a real pricing bug can't
  hide behind only one of the two call paths. See docs/AI_AUDIT.md for a
  cross-cutting bug this structure surfaced (`ExplainReport` properties
  reading the engine's Decimal context inconsistently).

### Settlement bounds: `issue_date <= settlement_date < maturity_date`
- **Decision:** both endpoints are checked and rejected with a clear
  `ValueError`: `settlement_date < issue_date` ("must be on or after
  issue_date") and `settlement_date >= maturity_date` ("must be strictly
  before... maturity_date"). Settlement exactly on `maturity_date` is
  rejected, not just settlement strictly after it.
- **Why reject settlement == maturity_date:** by that date the bond has
  been fully redeemed; there is no future cash flow left to price. The
  brief's edge case is "settlement one day before maturity" (which is
  supported and tested), not "on" maturity — treating the boundary itself
  as invalid, rather than silently returning a price of 0 or just the
  final coupon, is the clearer, more defensible behaviour to defend live.

## Phase 4

### Solver: safeguarded Newton, bracket grown adaptively from a fixed seed
- **Decision:** `yield_from_price` always starts bracketing from `lo=0,
  hi=0.01` and grows the bracket by averaging `lo` toward the convention's
  domain floor (`-frequency` for periodic, `-1` for annual-effective) and
  doubling `hi`, stopping each side as soon as its sign condition is met.
  Each solve iteration then tries a Newton step and only accepts it if it
  lands strictly inside the current bracket; otherwise it bisects.
- **Why this is safe to call "guaranteed":** price (hence `error(y) =
  price(y) - target`) is strictly decreasing in `y` because every
  remaining cash flow is non-negative and every discount factor shrinks
  as `y` grows — so there is exactly one root, bracketing can't fail to
  find a sign change (short of the target price being literally
  unreachable, e.g. negative), and bisection alone would already
  converge; Newton is just used to get there faster when it's safe to.
- **Analytic derivative, not numeric:** `_price_and_derivative` computes
  `d(price)/dy` in closed form per cash flow (`PV_i * (-n_i)/(f+y)` for
  periodic, `PV_i * (-n_i/f)/(1+y)` for annual-effective) rather than
  bumping and re-differencing — exact, and reused unchanged by
  `risk.py`'s first-derivative term.

### Risk measures are the exact derivatives of the same discounting formula
- **Decision:** `modified_duration = -d(price)/dy / price` and
  `convexity = d^2(price)/dy^2 / price` use closed-form first/second
  derivatives of `reference.py`'s own discounting formula (per cash flow:
  `PV_i * n_i*(n_i+1)/(f+y)^2` for the second derivative, periodic case),
  not a numerical approximation.
- **Why:** this is what makes "analytic duration/PV01 agree with
  finite-difference bump-and-reprice" a meaningful invariant rather than
  two numerical approximations agreeing by luck — the analytic side is
  exact by construction, so the test is really checking the finite
  difference converges to it, not checking two guesses against each
  other.
- **PV01 is bump-and-reprice, not duration x price x 1bp:** `compute_risk`
  returns `pv01 = price(y) - price(y + 1bp)`, computed by actually
  repricing, not derived from `modified_duration`. The analytic
  first-derivative is still used for `modified_duration` itself; PV01
  separately uses the real, convexity-inclusive number because that's
  what the name is expected to mean operationally.
- **Macaulay duration is the direct PV-weighted-average-time definition**
  (`sum(PV_i * t_i_years) / price`), not derived backward from modified
  duration via `D_mac = D_mod * (1+y/f)`. Both are textbook-equivalent;
  computing it directly is more transparent to defend and is what makes
  the zero-coupon invariant (`duration == time to maturity`) true by
  construction rather than by algebraic coincidence — only the final
  cash flow is nonzero, so the weighted average collapses to its time
  exactly.

## Phase 5

### Hypothesis dates use day-of-month 1-28 only
- **Decision:** every generated date in `tests/invariants/strategies.py`
  has `day` drawn from `1..28`, never 29-31.
- **Why:** `shift_months`' end-of-month clamping (Phase 2) is not always
  invertible (31 Mar back 1 month, then forward 1 month, lands on 28/29
  Mar, not 31 Mar back). Restricting to day<=28 makes every shift exact
  and reversible, so a "regular" (stub-free) bond constructed by shifting
  forward from `issue_date` is *actually* stub-free when the schedule
  generator retraces it backward from `maturity_date` — the clamping
  edge cases already have their own dedicated, hand-verified unit tests
  (Phase 2), and don't need to also contaminate otherwise-unrelated
  property tests here.

### Two bond strategies: `general_bonds` (may stub) and `regular_bonds` (never does)
- **Decision:** `regular_bonds()` constructs `maturity_date` as an exact
  whole number of `shift_months` steps after `issue_date`, guaranteeing
  no front stub; `general_bonds()` picks `issue_date`/`maturity_date`
  independently, so a stub is likely but not guaranteed.
- **Why:** the par-price invariant needs stub-free bonds specifically
  (see the Phase 3 caveat above); every other invariant holds regardless
  of stubs, so they use the more general strategy for broader coverage.

### The par invariant is checked at every coupon date, with a loosened tolerance
- **Decision:** `test_par_bond_prices_at_exactly_100_on_any_coupon_date`
  iterates every due date of a stub-free bond (not just `issue_date`) and
  checks `abs(clean_price - 100) < 1E-28`, not exact equality.
- **Why not exact equality:** `Decimal.__pow__` still rounds its result
  to the context's 34 significant digits even for an exact integer
  exponent, since the true value of `(1+y)^-n` essentially never
  terminates at 34 digits. A `~1E-33`-to-`1E-30` residual is that
  rounding, not a pricing defect (see docs/AI_AUDIT.md, Phase 5) — `1E-28`
  is comfortably above that floor while still far tighter than anything
  financially meaningful.

### Macaulay duration's time axis is the full ISDA Actual/Actual, independent of the bond's own day-count
- **Decision:** `risk.compute_risk`'s weighted-time sum uses
  `daycount.actual_actual_isda_years(settlement_date, due_date)` — not
  `periods_from_settlement / frequency` (the discounting axis), and not
  the bond's configured `day_count` convention either.
- **Why not the discounting axis:** that axis deliberately treats the
  *current* period as exactly `1/frequency` years for compounding
  purposes, which is right for pricing but wrong for a genuine stub
  period whose real length differs a lot from `1/frequency` years (see
  docs/AI_AUDIT.md, Phase 5, for the Hypothesis failure that caught this).
- **Why not the bond's own `day_count`:** `ACT_ACT_INDIA` is a
  single-denominator simplification (Phase 1) that's only exact for a
  span up to about a year; duration sums real time across the *entire*
  remaining life of the bond, which for a long bond spans many years and
  many leap days. Duration is a real-time risk measure, not an
  accrued-interest figure, so it gets its own exact (if more work to
  compute), convention-independent real-time measure instead of
  inheriting a simplification that was never meant to apply beyond one
  coupon period.
- Every invariant test that needs an independent "years to maturity" for
  comparison uses this same shared function (not a hand-rolled
  `days/365`), for the same reason noted for Decimal context above: an
  independently-computed reference value must use the identical,
  correct formula, or a passing/failing assertion is really just testing
  whether two *different* approximations happen to agree.

## Phase 6

### Batch engine is split: Decimal schedule-building once, NumPy discounting repeatedly
- **Decision:** `batch.py` has two stages. `build_batch_matrices` builds
  each bond's schedule and cashflows exactly like the reference engine
  (Decimal, one bond at a time - inherently not vectorisable, since each
  bond's calendar/day-count/stub structure is genuinely bond-specific),
  padding the results into fixed-width float64 `periods`/`amounts`
  matrices. `price_from_matrices` then discounts and sums with plain
  NumPy array arithmetic across the whole batch in one shot.
- **Why split instead of one `price_batch` doing everything:** real
  usage reprices the *same* bonds against many yield scenarios far more
  often than it rebuilds their schedules from scratch (duration/
  convexity bump-and-reprice, scenario grids, etc.) — so "batch
  throughput" meaningfully means the second stage's speed, not how fast
  Python can construct 100,000 `TermSheet` schedules. The benchmark
  (bench/) times only `price_from_matrices`, with matrix-building done
  once beforehand, to measure that honestly. `price_batch` (one-shot,
  does both stages) still exists as the convenient default for a single
  batch call.
- **Padding is self-cancelling:** padded cells are 0 in `amounts` and 0
  in `periods`; `0 * (1+y/f)^0 = 0` regardless of the (finite) discount
  factor at the padded exponent, so padding never perturbs the sum.

### Parity tolerance is 1e-8 on price per 100 (float64 vs. 34-digit Decimal)
- **Decision:** `tests/parity/test_batch_parity.py` checks the two
  engines agree to `1e-8` on clean price per 100, across 5,000
  independently-seeded random bonds covering every day-count convention,
  all six frequencies, and a wide yield range (`-50%` to `+500%`).
- **Why 1e-8, not tighter:** this is the brief's own stated tolerance.
  float64 has about 15-17 significant decimal digits; for prices in the
  tens-to-hundreds range, that bounds float64's own rounding error well
  below 1e-8 for a single arithmetic op, but the batch path sums many
  cash flows and intermediate powers, each with its own rounding, so a
  tighter tolerance would start to measure float64's accumulated
  rounding rather than a genuine discrepancy between the two engines.

### Benchmark throughput uses a tiled representative pool, not 100,000 unique bonds
- **Decision:** `benchmark.py` builds one fixed pool of 200 diverse
  bonds (random seed, every day-count and frequency represented), then
  tiles it with `np.tile` to reach each target batch size (1k/10k/100k)
  for the throughput measurement.
- **Why:** the throughput number is meant to characterise the NumPy
  discounting kernel's speed as a function of batch size, not the cost
  of inventing 100,000 distinct term sheets (a one-time, non-repeated
  cost in any real deployment, and dominated by Python object
  construction rather than anything this engine is trying to
  demonstrate). Tiling keeps the benchmark fast and reproducible while
  still exercising a realistically varied cash-flow-count distribution
  per row (not all bonds in the pool have the same number of coupons).

## Phase 7

### Discounting is tied to coupon frequency, not to the accrual day count - by design
- **Decision:** `reference.discount_cashflows`'s "periodic" convention
  treats every *regular* coupon period as exactly `1/frequency` of a
  year for discounting purposes, regardless of which day-count
  convention governs that bond's accrued interest. This was already the
  Phase 3 design; Phase 7's QuantLib parity work is what forced a full
  accounting of its consequences, so it's recorded properly here.
- **What this gets right:** it is what makes the par-price invariant
  (coupon rate == yield => clean price == 100 exactly) hold for *every*
  day-count convention, not just ACT_ACT_ICMA. If discounting instead
  used each period's own day-count year-fraction directly (e.g. ACT_365F
  treating a real 182-or-184-day semiannual period as `182/365` or
  `184/365` of a year, not a clean `0.5`), the classic telescoping proof
  behind that identity breaks down - the exponents are no longer evenly
  spaced integers, so the geometric sum no longer collapses to par.
- **What this means for QuantLib parity, explicitly:** QuantLib's
  `InterestRate(rate, dayCounter, Compounded, frequency)` ties
  discounting directly to `dayCounter`, which is a different (also
  legitimate) modeling choice. The two models are mathematically
  identical only for ACT_ACT_ICMA (its `fraction()` is already defined
  relative to the period, so "1/frequency year per regular period" and
  "this day count's year-fraction per regular period" are the same
  number by construction) - confirmed empirically:
  `tests/parity/test_quantlib_parity.py`'s ACT_ACT_ICMA case matches
  QuantLib's clean price, dirty price, *and* accrued interest to
  float64 precision; the other conventions match on accrued interest
  only (see the next entry), with price parity for them deliberately
  not claimed or tested.
- **Why not switch to QuantLib's model instead:** it would mean giving
  up the par-identity invariant for every convention except ACT_ACT_ICMA
  - and the par invariant is one of the brief's explicitly required
  invariants (Phase 5), stated without a day-count qualifier. Keeping
  discounting frequency-based, and running the external oracle on the
  one convention where both models agree, is the choice that satisfies
  both requirements honestly rather than silently narrowing one of them.

### Accrued interest uses direct multiplication, not a period-length ratio
- **Decision (supersedes part of the Phase 3 entry above):**
  `accrued_interest()` computes `coupon_rate * day_count.fraction(
  period_start, settlement) * 100` directly - no reference to the
  period's own full length. See docs/AI_AUDIT.md, Phase 7, for the bug
  this fixed (the old ratio formula only coincided with this for
  ACT_ACT_ICMA) and for the one consequence worth restating here: this
  correct formula can occasionally give accrued interest slightly
  *above* one regular coupon amount for a fixed-basis convention, when
  a specific period is longer than that convention's nominal period
  length. That is standard, documented behaviour of fixed-basis accrued
  interest (and matches QuantLib exactly) - not a defect to suppress.

## Phase 8

### API request/response models embed `TermSheet` directly
- **Decision:** every API request model (`SingleBondRequest`,
  `YieldRequest`, `BatchItem`) has a `term_sheet: TermSheet` field -
  `TermSheet` is already a Pydantic model, so FastAPI/Pydantic validate
  a malformed term sheet (bad dates, unknown convention name, negative
  coupon, ...) automatically as part of request parsing, returning a
  422 with Pydantic's own detail, before the endpoint function even
  runs. No separate request-level duplicate of those checks was needed.

### Engine `ValueError`/`SolverError` become HTTP 400, not 500
- **Decision:** every endpoint catches `ValueError` (and `/yield` also
  catches `SolverError`) and re-raises as `HTTPException(400,
  detail=str(exc))`, reusing the engine's own message verbatim.
- **Why:** these are genuinely client errors (e.g. "settlement after
  maturity", "target price unreachable") - the input was well-formed
  Pydantic-wise but not valid as a pricing request, which is a 400, not
  an unhandled-exception 500. The engine's error messages were already
  written to be clear for a human reading a traceback (Phase 3/4), and
  they read just as clearly as an HTTP error detail, so there's no
  separate message-translation layer to keep in sync.

### `/batch` converts NumPy float64 back to Decimal via `repr(float(x))`
- **Decision:** `BatchResultItem` fields are `Decimal`, built from
  `Decimal(repr(float(x)))` for each NumPy scalar, not `Decimal(x)`
  directly.
- **Why:** `Decimal(float_value)` constructs the *exact* binary value of
  that float64, which prints as a ~50-digit decimal full of
  floating-point noise (e.g. `97.690986573735931234...`) - accurate to
  float64 precision, but misleadingly over-precise-looking in a JSON
  response. `repr(float)` gives the shortest decimal string that
  round-trips to the same float64, so `Decimal(repr(x))` is the same
  *value* without the spurious extra digits.

### `cli.py demo` reads `data/sample_bonds.json` as pricing *requests*, not raw term sheets
- **Decision:** each entry in `data/sample_bonds.json` bundles a
  `term_sheet` with its own `settlement_date`, `yield_rate`, and
  `yield_convention` - a term sheet alone isn't enough to price a bond.
  Five bonds are included, each demonstrating something specific:
  semiannual at a mid-period settlement, a long-dated semiannual bond,
  quarterly frequency, a zero-coupon bond, and an explicit short front
  stub.
- The demo prints a summary table for every bond, then one full
  `explain_price` breakdown (the first bond) - showing both views (the
  "price, 4dp" output and the "why this price" per-cash-flow view) the
  brief's UI design section (#3) asks for, without requiring a human to
  run two separate commands to see both.

## Phase 10

### SUBMISSION.md is a draft with placeholders, not a finished document
- **Decision:** `SUBMISSION.md` follows the required template exactly
  and is filled in with real, verifiable content (architecture,
  invariants, and `bench/results.json`'s actual numbers — never
  invented ones) for every section except the header's personal fields
  (candidate name, institution/roll, GitHub link, commit hash), which
  are left as explicit `[FILL IN - ...]` placeholders only the
  candidate can fill in correctly, and ends at 792 words, under the
  800-word cap counting the header too.
- **Why a draft, not a final submission:** the brief explicitly asks
  for a draft "for me to rewrite in my own words" - producing a
  polished, first-person final version on the candidate's behalf would
  work against the point of that instruction (the candidate needs to
  actually understand and be able to defend every sentence live).

### Word-count check is a real, enforced Makefile target
- **Decision:** `make check-submission-wordcount` runs `wc -w` against
  `SUBMISSION.md` and fails the build if it exceeds 800; `make lint`
  depends on it, so an over-length submission draft is caught the same
  way a lint error would be, not just remembered informally.

## Phase 11

### The one deliberately non-exact version in the whole project
- **Decision:** `[build-system].requires` in `pyproject.toml` is
  `"uv_build>=0.9.5,<0.10.0"` - a range, not an exact pin, generated by
  `uv init` itself and left as-is.
- **Why this doesn't violate "strict dependency pinning":** `uv_build`
  is the *build backend* (the tool that packages `bondengine` into a
  wheel), not a runtime or dev dependency - it is never installed in
  the shipped Docker image, and `uv.lock` still pins the exact version
  of every real dependency (runtime and dev) that actually ends up
  installed anywhere. Ranged build-backend constraints (compatible
  within a minor version) are uv's own standard convention, the same
  way `setuptools>=X` or `poetry-core>=X` ranges are standard for other
  backends - pinning it exactly would be unusual, not more correct.

### CORS is wide open, deliberately, and only because the server is loopback-only
- **Decision:** `api/app.py` adds `CORSMiddleware` with `allow_origins=["*"]`.
- **Why this is safe here:** the server binds to `127.0.0.1`, so only a
  browser running on this same machine can reach it regardless of CORS -
  CORS only governs whether that browser's own JavaScript (e.g. a page
  open in another tab) is allowed to read the response, not who can
  reach the port. Opening it widely was specifically to let a separate
  project-showcase page call the local API for a live demo. This would
  not be an appropriate setting for a server bound to a public address.

### Dockerfile fix found by reasoning, not by actually building it
- See docs/AI_AUDIT.md, Phase 11, for the `--no-editable` fix itself.
  Recorded here because it's the clearest example in this project of
  the gap between "the code should be correct" and "the code has been
  run": static review found and fixed a real bug, but without Docker
  available, there was no way to confirm the fix empirically. Flagged
  prominently (Dockerfile header comment, README status section,
  AI_AUDIT.md) as the top item to verify before the Sunday deadline.

## Phase 9 (stretch, partial)

### Z-spread implemented; the rest of the stretch list deliberately was not
- **Decision:** of the brief's stretch items (callable/putable YTW,
  step-up coupons, amortising principal, Z-spread, a Streamlit UI), only
  Z-spread (`pricing/zspread.py`, `POST /zspread`) was built.
- **Why this one:** it reuses machinery that already exists and is
  already tested - `reference.schedule_cashflows` for "which cash flows
  remain and when," and the exact safeguarded Newton + bisection pattern
  from `solver.py` for the root-find itself - rather than requiring a new
  pricing path (callable bonds need an option model; step-up coupons and
  amortisation need schedule/cashflow changes that touch more of the
  engine). It is also a genuine, separate piece of functionality, not
  cosmetic: a flat yield answers "what single rate prices this bond's own
  cash flows," Z-spread answers "how much extra yield over the market's
  *actual* curve shape does this bond offer" - a real relative-value
  question a flat yield can't answer on its own.

### `reference.py` refactored to extract `schedule_cashflows`
- **Decision:** the "which periods are still outstanding as of
  settlement, with `periods_from_settlement` computed" logic that used to
  live inside `discount_cashflows` is now its own function,
  `schedule_cashflows`, returning `ScheduledCashflow` (period + cashflow +
  day-count fraction + periods-from-settlement, nothing discounted yet).
  `discount_cashflows` (flat yield) and `zspread.py` (curve + spread) both
  build their own discounting on top of the same shared output.
- **Why:** the alternative was duplicating the "walk the schedule, find
  the current period, compute the fractional-period ratio" logic inside
  `zspread.py` - exactly the kind of duplication that let the Phase 7
  accrued-interest bug happen (two places computing something that should
  agree, quietly drifting apart). Verified behavior-preserving: the full
  146-test suite still passed, unchanged, immediately after this refactor
  and before `zspread.py` was written on top of it.

### ZeroCurve: linearly interpolated, flat-extrapolated, periodic rates
- **Decision:** `ZeroCurve` takes `(tenor_years, periodic_rate)` points,
  sorted, with linear interpolation between them and the nearest
  endpoint's rate held flat beyond either end.
- **Why periodic rates, not continuously-compounded zero rates:** every
  other rate in this engine (the bond's own yield) is periodic,
  compounding at the bond's coupon frequency - using a different
  compounding basis for the curve would mean converting between
  conventions on every call for no real benefit, and this is a
  demonstration curve, not a market data feed.
- `TODO-VERIFY`: the sample curve used in examples/tests (a handful of
  G-Sec-like tenor/rate points) is illustrative, not live market data -
  the same spirit as the placeholder NSE holiday files (Phase 1).

## Post-submission review: Pricing Validation Report

### A generated report (`make validate`), not a live `/validate` API endpoint
- **Decision:** external feedback on this project suggested a `POST
  /validate` endpoint that compares bondengine against QuantLib live, on
  demand. Built `bench/validation_report.py` (`make validate`) instead -
  a standalone script that runs the comparison and writes
  `docs/VALIDATION_REPORT.md` + `bench/validation_report.json`, in the
  same pattern as `bench/benchmark.py`.
- **Why not a live endpoint:** QuantLib is deliberately a test/dev-only
  dependency (Phase 0) - the runtime Docker image never installs it,
  which keeps the shipped artifact free of a heavy C++-backed wheel it
  doesn't need. A live `/validate` endpoint would require QuantLib in
  the production image just to answer a question whose answer doesn't
  change between requests (the engine's agreement with QuantLib is a
  property of the code, not of any particular request). Running the
  comparison once and publishing the result is the same evidence without
  that cost, and it's exactly what `tests/parity/test_quantlib_parity.py`
  already does as pytest assertions - this script reuses the identical
  helpers (`tests/parity/quantlib_helpers.py`) and fixtures, just
  collecting the actual measured differences into a report instead of
  only asserting they're below a threshold.
- **Scope is stated, not implied:** the report explicitly lists which
  conventions were checked and marks `ACT_ACT_INDIA` as `NOT_COVERED`
  with a reason (no QuantLib equivalent), rather than a report that only
  shows passing conventions and lets a reader assume full coverage.

### Risk-scenario sweep (`pricing/scenarios.py`, `POST /risk/scenarios`) composes existing functions, adds no new math
- **Decision:** `compute_risk_scenarios` calls `price_from_yield` and
  `compute_risk` once per requested yield shock (default: -200/-100/-50/
  0/+50/+100/+200bps) and assembles the results into one table - a
  "what happens to price, duration, convexity and PV01 if the market
  yield moves" view, reusing machinery that's already tested rather than
  building a fourth way to discount a cash flow.
- **Why a real feature, not just a UI demo:** the same question ("how
  sensitive is this bond to a yield move") can be, and was, demonstrated
  on the project's showcase page with sliders and a live chart - but
  that page isn't part of the graded codebase. Putting the actual
  sweep logic in `src/bondengine/pricing/` and exposing it as a tested
  API endpoint means the capability exists in the engine itself, not
  only in a demo wrapped around it.
- **Zero-shock sanity check, not just a smoke test:** `shocks_bps=(...,
  0, ...)` must reproduce `price_from_yield`/`compute_risk` called
  directly, *exactly* (not just "close") - verified in
  `tests/unit/test_scenarios.py`, since any drift there would mean the
  composition introduced a bug rather than simply reusing the existing,
  already-correct functions.
