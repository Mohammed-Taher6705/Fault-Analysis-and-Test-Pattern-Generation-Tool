"""Tests for the whole-file checks: semantic errors E04, E05, E06, E08, E09."""

from pathlib import Path

import pytest

from fatag.model import NetlistError
from fatag.parser import check_semantics, parse_statements
from tests.c17_golden import C17_BENCH

BENCHMARKS = Path(__file__).parent.parent / "benchmarks"


def check(text):
    check_semantics(parse_statements(text))


def test_c17_is_valid():
    check(C17_BENCH)


@pytest.mark.parametrize("path", sorted(BENCHMARKS.glob("*.bench")), ids=str)
def test_every_benchmark_is_valid(path):
    check(path.read_text(encoding="utf-8"))


def test_forward_reference_is_legal():
    # y uses t on line 3, but t is only defined on line 4.
    check("INPUT(a)\nOUTPUT(y)\ny = NOT(t)\nt = NOT(a)\n")


def test_pi_may_also_be_po():
    check("INPUT(a)\nOUTPUT(a)\n")


# Each case: (netlist, expected code, expected line).
BAD_NETLISTS = [
    # E04 duplicate driver: two gates, or INPUT + gate (either order)
    ("INPUT(a)\nOUTPUT(x)\nx = NOT(a)\nx = BUFF(a)\n", "E04", 4),
    ("INPUT(a)\nOUTPUT(a)\na = NOT(a)\n", "E04", 3),
    ("INPUT(b)\nOUTPUT(a)\na = NOT(b)\nINPUT(a)\n", "E04", 4),
    # E05 undriven net, reported at its first use
    ("INPUT(a)\nOUTPUT(x)\nx = AND(a, ghost)\ny = NOT(ghost)\n", "E05", 3),
    # E06 OUTPUT of a net that does not exist
    ("INPUT(a)\nOUTPUT(a)\nOUTPUT(zzz)\n", "E06", 3),
    # vdd/gnd are not supported: an undriven constant is E05 (decided 2026-12-11)
    ("INPUT(a)\nOUTPUT(x)\nx = AND(a, vdd)\n", "E05", 3),
    ("INPUT(a)\nOUTPUT(x)\nx = OR(a, gnd)\n", "E05", 3),
    # E08 duplicate INPUT or OUTPUT declaration
    ("INPUT(a)\nINPUT(a)\nOUTPUT(a)\n", "E08", 2),
    ("INPUT(a)\nOUTPUT(a)\nOUTPUT(a)\n", "E08", 3),
    # E09 no INPUT or no OUTPUT (line 0 = whole file)
    ("OUTPUT(x)\nx = NOT(y)\n", "E09", 0),
    ("INPUT(a)\nx = NOT(a)\n", "E09", 0),
    ("# only a comment\n", "E09", 0),
    # Two errors: the one on the smaller line wins
    ("INPUT(a)\nOUTPUT(x)\nx = NOT(ghost)\nINPUT(a)\n", "E05", 3),
]


@pytest.mark.parametrize(("text", "code", "line"), BAD_NETLISTS)
def test_semantic_errors(text, code, line):
    with pytest.raises(NetlistError) as err:
        check(text)
    assert err.value.code == code
    assert err.value.line_no == line
    assert err.value.exit_code == 3
