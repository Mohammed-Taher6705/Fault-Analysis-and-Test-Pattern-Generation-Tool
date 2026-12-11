"""Tests for the uncollapsed fault list in fatag/faults.py (FR3, first half)."""

from pathlib import Path

import pytest

from fatag.faults import build_fault_list, fault_label
from fatag.parser import parse_bench, read_bench
from tests import c17_golden as g

BENCHMARKS = sorted((Path(__file__).parent.parent / "benchmarks").glob("*.bench"))


@pytest.fixture
def c17():
    return parse_bench(g.C17_BENCH, "c17")


def test_c17_counts(c17):
    fl = build_fault_list(c17)
    assert len(fl.faults) == g.UNCOLLAPSED  # 34
    assert fl.count(0) == g.UNCOLLAPSED_SA0  # 17
    assert fl.count(1) == g.UNCOLLAPSED_SA1  # 17
    assert fl.collapsed is False


def test_ids_follow_line_order_sa0_first(c17):
    fl = build_fault_list(c17)
    for i, fault in enumerate(fl.faults):
        assert fault.id == i
        assert fault.line == i // 2
        assert fault.stuck_at == i % 2


def test_c17_first_faults_and_a_branch(c17):
    labels = [fault_label(f, c17) for f in build_fault_list(c17).faults]
    assert labels[:4] == ["G1gat SA0", "G1gat SA1", "G2gat SA0", "G2gat SA1"]
    assert "G3gat->G11gat SA1" in labels  # branch faults are separate faults
    assert len(set(labels)) == len(labels)  # no fault listed twice


@pytest.mark.parametrize("path", BENCHMARKS, ids=lambda p: p.stem)
def test_two_faults_per_line_on_every_benchmark(path):
    circuit = read_bench(path)
    fl = build_fault_list(circuit)
    assert len(fl.faults) == 2 * len(circuit.lines)
    assert fl.count(0) == fl.count(1) == len(circuit.lines)
