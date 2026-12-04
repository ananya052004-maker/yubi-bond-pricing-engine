"""bondengine: deterministic, high-precision bond pricing for Indian corporate bonds."""

import decimal

# The one piece of shared state the engine allows (see docs/DECISIONS.md).
# Pricing code enters it explicitly via `with decimal.localcontext(DECIMAL_CONTEXT):`
# rather than mutating the global default context, so it never leaks into unrelated code.
DECIMAL_CONTEXT = decimal.Context(prec=34, rounding=decimal.ROUND_HALF_EVEN)


def main() -> None:
    from bondengine.cli import main as cli_main

    raise SystemExit(cli_main())
