"""Tests for the .bench grammar: syntax errors E01, E02, E03, E10."""

from pathlib import Path

import pytest

from fatag.model import GateType, NetlistError
from fatag.parser import GATE, INPUT, OUTPUT, Statement, parse_statements
from tests.c17_golden import C17_BENCH

BENCHMARKS = Path(__file__).parent.parent / "benchmarks"


def test_input_output_and_gate_lines():
    text = "INPUT(a)\nOUTPUT(y)\ny = NAND(a, b, c)\n"
    assert parse_statements(text) == [
        Statement(INPUT, 1, "a"),
        Statement(OUTPUT, 2, "y"),
        Statement(GATE, 3, "y", GateType.NAND, ("a", "b", "c")),
    ]


def test_keywords_are_case_insensitive_and_buf_is_buff():
    text = "input(a)\nOutput(y)\ny = buf(a)\n"
    assert parse_statements(text) == [
        Statement(INPUT, 1, "a"),
        Statement(OUTPUT, 2, "y"),
        Statement(GATE, 3, "y", GateType.BUFF, ("a",)),
    ]


def test_a_net_may_be_named_like_a_keyword():
    # Position decides: before '=' it is a net, after '=' it is a gate.
    [stmt] = parse_statements("AND = NAND(INPUT, output)")
    assert stmt == Statement(GATE, 1, "AND", GateType.NAND, ("INPUT", "output"))


def test_c17_parses():
    stmts = parse_statements(C17_BENCH)
    assert [s.kind for s in stmts].count(GATE) == 6


@pytest.mark.parametrize("path", sorted(BENCHMARKS.glob("*.bench")), ids=str)
def test_every_benchmark_parses(path):
    assert parse_statements(path.read_text(encoding="utf-8"))


# Each case: (line, expected code). The bad line is always line 3.
BAD_LINES = [
    # E01 unknown gate type
    ("x = FOO(a, b)", "E01"),
    ("x = INPUT(a)", "E01"),
    ("x = FOO(a", "E01"),  # first problem from the left wins
    # E02 malformed line
    ("= NAND(a, b)", "E02"),
    ("x NAND(a, b)", "E02"),
    ("x = (a, b)", "E02"),
    ("x = NAND a, b)", "E02"),
    ("x = NAND(, b)", "E02"),
    ("x = NAND(a,, b)", "E02"),
    ("x = NAND(a, , b)", "E02"),  # spaces don't matter
    ("x = NAND(a, b,)", "E02"),
    ("x = NAND(a b)", "E02"),
    ("x = NAND(a, b", "E02"),
    ("x = NAND(a, b) c", "E02"),
    ("x = NAND(a, b);", "E02"),
    ("x =", "E02"),
    ("INPUT(a, b)", "E02"),
    ("INPUT()", "E02"),
    ("INPUT a", "E02"),
    ("OUTPUT(y", "E02"),
    ("NAND(a, b)", "E02"),
    # E03 wrong input count
    ("x = NOT(a, b)", "E03"),
    ("x = BUFF()", "E03"),
    ("x = NAND(a)", "E03"),
    ("x = XOR(a)", "E03"),
    ("x = AND()", "E03"),
    # E10 unsupported construct
    ("x = DFF(a)", "E10"),
    ("x = dff(a)", "E10"),
]


@pytest.mark.parametrize(("line", "code"), BAD_LINES)
def test_syntax_errors(line, code):
    text = f"INPUT(a)\nINPUT(b)\n{line}\nOUTPUT(x)\n"
    with pytest.raises(NetlistError) as err:
        parse_statements(text)
    assert err.value.code == code
    assert err.value.line_no == 3
    assert err.value.exit_code == 2
