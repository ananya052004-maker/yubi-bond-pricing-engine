# AI assistance audit log

Honest record of real bugs or wrong assumptions caught in AI-generated code
during this project: what was wrong, how it was found, and the fix. Entries
are added only when something actually went wrong and was caught — never
fabricated for the sake of having an entry.

## Phase 0

### `bondengine.cli` hello command read the wrong Decimal context
- **What was wrong:** `_cmd_hello` was written to print
  `decimal.getcontext().prec` / `.rounding` — the thread's *global default*
  Decimal context (prec=28) — instead of the engine's explicit
  `bondengine.DECIMAL_CONTEXT` (prec=34, ROUND_HALF_EVEN) that the module
  actually imported and was supposed to be reporting on.
- **How it was found:** ran `python -m bondengine.cli hello` as a manual
  smoke test right after writing it and read the output (`prec=28`), which
  didn't match the `DECIMAL_CONTEXT` just defined in `__init__.py`.
- **Fix:** changed the two `decimal.getcontext()` calls to read from
  `DECIMAL_CONTEXT` directly; removed the now-unused `import decimal` from
  `cli.py`. Re-ran the command and confirmed it now prints `prec=34
  rounding=ROUND_HALF_EVEN`.

## Phase 3

### `ExplainReport.dirty_price`/`clean_price` silently lost precision outside the pricing call
- **What was wrong:** `ExplainReport` originally exposed `dirty_price` and
  `clean_price` as `@property` methods that summed `Decimal` present
  values on *every access*. `explain_price()` builds the report inside
  `with decimal.localcontext(DECIMAL_CONTEXT):` (34 digits), but a
  property body only runs when something *reads* the attribute — by then
  the `with` block has already exited, so the summation silently ran
  under Python's default Decimal context (28 digits) instead.
- **How it was found:** `tests/unit/test_explain.py::test_explain_matches_price_from_yield`
  failed: `report.dirty_price` (28-digit, rounded) did not equal
  `price_from_yield(...).dirty_price` (34-digit, exact) for the identical
  bond/settlement/yield — e.g. `101.8646424112006067909564880` vs.
  `101.8646424112006067909564880048972`. Two more tests failed the same
  way for the same underlying reason (summing/subtracting the engine's
  Decimal outputs from ordinary test code, outside any explicit context).
- **Fix:** `dirty_price` and `clean_price` are now plain fields on
  `ExplainReport`, computed once inside `explain_price()`'s own
  `localcontext` block, not recomputed later under whatever context
  happens to be ambient. The three affected tests were also fixed to wrap
  their own Decimal arithmetic in `with decimal.localcontext(DECIMAL_CONTEXT):`
  when deriving a value from the engine's results, since *any* arithmetic
  on a 34-digit Decimal done outside that context — even by calling code,
  not just inside the engine — gets silently rounded to 28 digits first.
  This is a real, general gotcha for `decimal.Context` objects that are
  passed around rather than set globally (see the Phase 0 "explicit
  Decimal context" entry in docs/DECISIONS.md): the context only applies
  to operations executed while it is active, never to the Decimal values
  themselves.

## Phase 4

### Test tolerance for the analytic-vs-bump duration cross-check was too tight
- **What was wrong:** `test_analytic_modified_duration_matches_bump_and_reprice`
  asserted the exact analytic `modified_duration` agreed with
  `modified_duration_bump`'s central-difference estimate (at the default
  1bp bump) to within `1E-9`. This isn't a precision the method can
  deliver: a central difference's own truncation error is
  `O(bump^2)`, so at `bump = 1E-4` the two were only ever going to agree
  to roughly `1E-8`, not `1E-9` — I picked the tolerance without working
  out what the numerical method could actually achieve.
- **How it was found:** the test failed immediately on first run, with
  actual errors of `3.7E-8` and `4.9E-8` (periodic and annual-effective
  respectively) — both an order of magnitude over the `1E-9` tolerance,
  consistent with `O(bump^2)` truncation at `bump=1E-4`.
- **Fix:** rather than loosen the tolerance (which would make the
  cross-check weaker at catching a real analytic-formula bug), the test
  now calls `modified_duration_bump(..., bump=Decimal("1E-6"))`
  specifically for this comparison — a hundredth of the default bump,
  cutting truncation error by roughly `100^2 = 10,000x` — and keeps the
  original `1E-9` tolerance. `compute_risk`'s own PV01 still uses the
  market-standard 1bp bump by default; only the numerical
  cross-check's bump changed.

## Phase 5

### Macaulay duration used the discounting axis as a stand-in for real time
- **What was wrong:** `risk.compute_risk` computed each cash flow's
  weighted time as `periods_from_settlement / frequency`. That axis is
  *correct* for discounting (the periodic/street convention deliberately
  treats "the current period" as exactly `1/frequency` years for
  compounding purposes, regardless of its real calendar length — see
  `reference.py`), but Macaulay duration is a real-time measure and I'd
  silently reused the wrong axis for it.
- **How it was found:** Hypothesis (`tests/invariants/`) generated a
  pathological but entirely valid bond — annual frequency (`frequency=1`,
  so a *formal* period is 12 months), but only 1 month from issue to
  maturity, making that single period a stub far shorter than a formal
  period. `test_macaulay_duration_never_exceeds_time_to_maturity` failed:
  the engine reported a Macaulay duration of exactly `1` (one formal
  *period*, i.e. 1 year under annual frequency) for a bond that matures
  in `31/365 ≈ 0.085` real years — duration exceeding time-to-maturity
  more than tenfold, for a zero-coupon-equivalent case where they must be
  equal. A hand-picked unit test would have been very unlikely to hit
  this combination (extreme frequency/stub-length mismatch); this is
  exactly the kind of input property-based testing exists to find.
- **Fix:** added `daycount.actual_actual_isda_years(start, end)` — the
  full ISDA Actual/Actual algorithm (each day attributed to its own
  calendar year's length, summed), correct for a span of any length —
  and switched `compute_risk`'s weighted-time sum to use it on real
  calendar dates (`settlement_date` to each cash flow's due date)
  instead of the discounting-axis period count. `modified_duration` and
  `convexity` were untouched (they are genuinely the derivative of the
  discounting formula, so the periods axis is correct there).
- **A second, smaller issue surfaced while fixing this:** my first
  attempt used a flat `/365` for real years, which is exact for a
  same-calendar-year span but biased for any span crossing a leap day —
  caught immediately by a *different*, pre-existing unit test
  (`test_zero_coupon_macaulay_duration_equals_time_to_maturity`, a
  5-calendar-year span covering two leap years) regressing from passing
  to failing by exactly the extra-leap-day amount. Fixed by implementing
  the real ISDA algorithm instead of a shortcut.

### Test assumed Decimal power gives an exact result for integer exponents
- **What was wrong:** the par-price invariant test asserted
  `clean_price == Decimal(100)` exactly. Decimal's `**` is exact for an
  integer exponent only in the sense of using the correct algorithm (no
  approximation); the *result* is still rounded to the context's 34
  significant digits whenever the true mathematical value needs more
  digits than that to represent exactly — which `(1+y)^-n` almost always
  does for a real coupon rate.
- **How it was found:** failed immediately with a residual of exactly
  `1E-33` to `1E-30` depending on the random bond, consistent with
  34-digit rounding noise, not a pricing error.
- **Fix:** loosened the assertion to `abs(clean_price - 100) < 1E-28` —
  far tighter than anything financially meaningful, but comfortably
  above the rounding floor.

## Phase 6

### Hypothesis's default 200ms per-example deadline made the suite flaky
- **What was wrong:** `tests/conftest.py`'s registered profile didn't set
  `deadline`, so Hypothesis used its default 200ms-per-example timing
  check. The round-trip invariant (`price -> yield -> price`) runs the
  solver, which for a bond with many periods (e.g. monthly frequency
  over ~13 years, ~160+ cash flows, each needing schedule/cashflow
  construction on every solver iteration) can legitimately take longer
  than 200ms, and that wall-clock time varies between runs on the same
  machine depending on load.
- **How it was found:** a full `make test` run failed with
  `hypothesis.errors.FlakyFailure` on
  `test_round_trip_price_yield_price` — it exceeded 200ms once (288ms)
  but not on Hypothesis's automatic re-check (174ms), which Hypothesis
  treats as "unreliable" and fails outright rather than silently
  ignoring.
- **Why this matters beyond just this one test:** `derandomize=True`
  (already set, Phase 5) only fixes *which* examples Hypothesis tries,
  not how long each one takes to run - a deadline is still a wall-clock
  timing assertion, and wall-clock timing is inherently non-deterministic
  across machines and even across runs on the same machine. A
  correctness suite that can fail based on incidental timing variance is
  exactly the kind of flakiness `make run`'s reproducibility requirement
  is meant to rule out.
- **Fix:** set `deadline=None` on the registered profile. Performance
  characterization has its own dedicated, honest home
  (`bench/benchmark.py`, Phase 6) with explicit latency/throughput
  numbers; the invariant suite's job is correctness, not speed, so it
  should never fail because something was merely slow.

## Phase 7

### Accrued interest used the wrong formula for every convention except ACT_ACT_ICMA
- **What was wrong:** since Phase 3, `accrued_interest()` computed
  `coupon_amount_for_period * (elapsed_fraction / full_fraction)` - a
  *ratio* of the period's own day-count fractions. For ACT_ACT_ICMA this
  is mathematically identical to the standard formula (its `fraction()`
  is defined relative to the period, so the period length cancels out of
  the ratio). For every other convention (ACT_365F, ACT_360,
  ACT_ACT_INDIA, THIRTY_360) it is *not* identical, and I had not
  actually checked that until building the QuantLib parity test.
- **How it was found:** built a QuantLib reference bond (ACT_365F,
  semiannual, matching conventions explicitly) and compared accrued
  interest for the same bond/settlement: ours gave `3.0330`, QuantLib
  gave `3.0247` - a ~0.3% discrepancy, too large to be floating-point
  noise. QuantLib computes accrued as `rate * dayCounter.yearFraction(
  periodStart, settlement) * face` directly, with no reference to the
  period's own actual length at all; mine divided by it.
- **Fix:** rewrote `accrued_interest()` to the direct formula:
  `coupon_rate * day_count.fraction(period_start, settlement) * 100`,
  matching QuantLib and standard market practice. Re-verified: accrued
  now matches QuantLib to float64 precision for all four "fixed-basis"
  conventions, and the ACT_ACT_ICMA case (price, dirty, *and* accrued)
  matches QuantLib to float64 precision as well, since nothing changed
  there mathematically.
- **A second thing this surfaced:** `accrued_interest` can now,
  correctly, occasionally *exceed* the regular coupon amount for a
  fixed-basis convention when a specific period is longer than the
  convention's nominal period length (e.g. a 184-actual-day semiannual
  period under ACT_ACT_INDIA's fixed-365 basis gives slightly *more*
  than half the annual coupon). Two existing tests
  (`tests/unit/test_reference.py` and `tests/edge/test_edge_cases.py`,
  both `test_settlement_one_day_before_maturity`) asserted `accrued <
  one regular coupon` and broke on exactly this case (`4.0110 > 4.00`).
  This is genuinely correct behaviour, not a bug the fix introduced -
  confirmed independently by QuantLib agreeing with the new value - so
  both tests were loosened to a generous bound (`< 4.5`) with a comment
  explaining why, rather than treating "never exceeds one coupon" as a
  hard invariant it turns out not to be for fixed-basis day counts. See
  docs/DECISIONS.md for why discounting itself was *not* changed to
  match QuantLib for these same conventions.

## Phase 11

### Dockerfile would likely have shipped a broken runtime image (now verified fixed)
- **What was wrong:** the builder stage's second `uv sync --locked
  --no-dev` (the one that installs `bondengine` itself, not just its
  dependencies) used none of uv's install-mode flags. `uv sync`
  installs the *local* project in **editable** mode by default (like
  `pip install -e .`), which means the venv at `/opt/venv` would contain
  a reference back to this build stage's `/build/src` directory - but
  the runtime stage only `COPY --from=builder /opt/venv /opt/venv`, it
  never copies `/build` itself. The runtime image would very likely
  fail on `import bondengine` (or silently resolve to nothing) with no
  obvious error until someone actually tried to run the built container.
- **How it was found:** re-reading the Dockerfile during Phase 11 final
  verification, specifically asking "does anything in this image
  reference a path that exists only in the builder stage?" - then
  confirmed uv's default editable-install behaviour by checking `uv
  sync --help` for the relevant flag, rather than assuming.
- **Fix:** added `--no-editable` to that `uv sync` call, which uv's own
  `--help` documents as installing "the project and any workspace
  members" non-editably - i.e. fully self-contained inside `/opt/venv`.
- **Verified:** Docker was unavailable on the machine this was developed
  on through Phase 10 (flagged since Phase 0). Before submission, Docker
  (via `colima`, since Docker Desktop itself wasn't installed either) was
  set up and `make run` was actually executed: a clean `docker build
  --no-cache` completed in ~22s, and `docker run --rm bondengine:latest
  demo` printed the correct pricing table and per-cash-flow explain
  breakdown for all 5 sample bonds, matching the expected output exactly.
  The `--no-editable` fix above was real and necessary.
