"""Deterministic Hypothesis profile: same seed every run, so `make run` is
byte-for-byte reproducible rather than fuzzing with a fresh random seed
each time.

`deadline=None`: several invariants exercise the solver (Newton +
bisection) on bonds with many periods (e.g. monthly frequency over ~13
years), which legitimately takes longer than Hypothesis's default 200ms
per-example deadline under load - and that wall-clock time varies run to
run on the same machine, which is exactly the kind of non-determinism
that should never gate a correctness suite. Performance is bench's job
(bench/benchmark.py), not this suite's.
"""

from hypothesis import settings

settings.register_profile("bondengine", derandomize=True, max_examples=200, deadline=None)
settings.load_profile("bondengine")
