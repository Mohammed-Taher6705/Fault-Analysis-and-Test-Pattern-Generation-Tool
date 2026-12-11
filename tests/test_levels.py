"""Tests for levelization, depth and circuit statistics."""

from pathlib import Path

import pytest

from fatag.model import GateType
from fatag.parser import parse_bench, read_bench
from tests import c17_golden as g

BENCHMARKS = Path(__file__).parent.parent / "benchmarks"


@pytest.fixture
def c17():
    return parse_bench(g.C17_BENCH, "c17")


def test_c17_levels_and_depth(c17):
    assert {n.name: n.level for n in c17.nets} == g.LEVELS
    assert c17.depth == g.DEPTH


def test_c17_topo_order_is_by_level(c17):
    names = [c17.nets[c17.gates[i].output].name for i in c17.topo_order]
    assert names == ["G10gat", "G11gat", "G16gat", "G19gat", "G22gat", "G23gat"]


def test_c17_statistics(c17):
    counts = c17.gate_type_counts()
    assert counts[GateType.NAND] == 6
    assert sum(counts.values()) == g.NUM_GATES  # §8.3: type counts sum to Gates
    assert GateType.INPUT not in counts
    assert len(counts) == 8  # every gate type listed, zeros included
    assert len(c17.nets) == len(c17.pis) + len(c17.gates)  # §8.3: Nets = PIs + Gates


def test_level_uses_the_highest_input():
    # t is level 1; y reads a (level 0) and t (level 1), so y is level 2
    c = parse_bench("INPUT(a)\nOUTPUT(y)\ny = AND(a, t)\nt = NOT(a)\n")
    assert {n.name: n.level for n in c.nets} == {"a": 0, "y": 2, "t": 1}
    assert c.depth == 2


def test_pi_only_circuit_has_depth_zero():
    c = parse_bench("INPUT(a)\nOUTPUT(a)\n")
    assert c.depth == 0
    assert c.topo_order == []


@pytest.mark.parametrize("path", sorted(BENCHMARKS.glob("*.bench")), ids=str)
def test_every_benchmark_levels(path):
    c = read_bench(path)
    levels = [c.nets[c.gates[i].output].level for i in c.topo_order]
    assert levels == sorted(levels)  # topo_order is by level
    for gate in c.gates:
        out = c.nets[gate.output].level
        assert out == 1 + max(c.nets[i].level for i in gate.inputs)
    assert sum(c.gate_type_counts().values()) == len(c.gates)
