"""Tests for topological order and combinational loop detection (E07)."""

from pathlib import Path

import pytest

from fatag.model import NetlistError
from fatag.parser import check_semantics, parse_statements, topological_order
from tests.c17_golden import C17_BENCH

BENCHMARKS = Path(__file__).parent.parent / "benchmarks"


def order(text):
    stmts = parse_statements(text)
    check_semantics(stmts)
    return topological_order(stmts)


def assert_is_topological(gates):
    """Every gate's inputs are PIs or outputs of gates placed before it."""
    gate_nets = {g.net for g in gates}
    done = set()
    for g in gates:
        for name in g.inputs:
            assert name not in gate_nets or name in done, f"{g.net} before {name}"
        done.add(g.net)


def test_c17_order():
    assert [g.net for g in order(C17_BENCH)] == [
        "G10gat",
        "G11gat",
        "G16gat",
        "G19gat",
        "G22gat",
        "G23gat",
    ]


def test_forward_references_are_reordered():
    text = "INPUT(a)\nOUTPUT(y)\ny = NOT(t)\nt = NOT(a)\n"
    assert [g.net for g in order(text)] == ["t", "y"]


def test_same_input_twice():
    text = "INPUT(a)\nOUTPUT(y)\nt = NOT(a)\ny = AND(t, t)\n"
    assert [g.net for g in order(text)] == ["t", "y"]


@pytest.mark.parametrize("path", sorted(BENCHMARKS.glob("*.bench")), ids=str)
def test_every_benchmark_has_a_topological_order(path):
    text = path.read_text(encoding="utf-8")
    gates = order(text)
    assert len(gates) == sum(s.kind == "GATE" for s in parse_statements(text))
    assert_is_topological(gates)


HEAD = "INPUT(a)\nOUTPUT(y)\n"  # lines 1 and 2


@pytest.mark.parametrize(
    ("body", "line", "loop"),
    [
        # self-loop
        ("y = AND(a, y)\n", 3, "y -> y"),
        # two-gate loop
        ("y = AND(a, z)\nz = NOT(y)\n", 3, "y -> z -> y"),
        # a gate behind the loop is stuck too, but is not reported
        ("y = AND(a, z)\nz = NOT(y)\nw = NOT(y)\n", 3, "y -> z -> y"),
        # the stuck gate on the smallest line is behind the loop
        ("w = NOT(p)\ny = BUFF(a)\np = AND(a, q)\nq = NOT(p)\n", 5, "p -> q -> p"),
        # three-gate loop
        ("y = NOT(c)\nb = NOT(y)\nc = AND(a, b)\n", 3, "y -> b -> c -> y"),
    ],
)
def test_combinational_loop_is_e07(body, line, loop):
    with pytest.raises(NetlistError) as err:
        order(HEAD + body)
    assert err.value.code == "E07"
    assert err.value.line_no == line
    assert err.value.message == f"combinational loop: {loop}"
    assert err.value.exit_code == 3
