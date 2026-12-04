import decimal

from bondengine import DECIMAL_CONTEXT
from bondengine.cli import build_parser


def test_decimal_context_is_precise_and_banker_rounded() -> None:
    assert DECIMAL_CONTEXT.prec == 34
    assert DECIMAL_CONTEXT.rounding == decimal.ROUND_HALF_EVEN


def test_cli_hello_runs() -> None:
    parser = build_parser()
    args = parser.parse_args(["hello"])
    assert args.handler(args) == 0
