"""Tests for equivalence collapsing in fatag/faults.py (§4.3, FR3)."""

from pathlib import Path

import pytest

from fatag.faults import (
    build_fault_list,
    collapse,
    evaluated_fault_list,
    fault_label,
)
from fatag.parser import parse_bench, read_bench
from tests import c17_golden as g

BENCHMARKS = Path(__file__).parent.parent / "benchmarks"


def labels(circuit, fault_list):
    return [fault_label(f, circuit) for f in fault_list.faults]


@pytest.fixture
def c17():
    return parse_bench(g.C17_BENCH, "c17")


def test_c17_counts(c17):
    fl = collapse(c17, build_fault_list(c17))
    assert len(fl.faults) == g.COLLAPSED  # 22
    assert fl.count(0) == g.COLLAPSED_SA0  # 11
    assert fl.count(1) == g.COLLAPSED_SA1  # 11
    assert fl.collapsed is True


def test_c17_classes(c17):
    full = build_fault_list(c17)
    fl = collapse(c17, full)
    merged = {
        fault_label(full.faults[rep], c17): sorted(
            fault_label(full.faults[f], c17) for f in members if f != rep
        )
        for rep, members in fl.classes.items()
        if len(members) > 1
    }
    assert merged == {
        "G1gat SA0": ["G10gat SA1", "G3gat->G10gat SA0"],
        "G2gat SA0": ["G11gat->G16gat SA0", "G16gat SA1"],
        "G3gat->G11gat SA0": ["G11gat SA1", "G6gat SA0"],
        "G10gat SA0": ["G16gat->G22gat SA0", "G22gat SA1"],
        "G11gat->G19gat SA0": ["G19gat SA1", "G7gat SA0"],
        "G16gat->G23gat SA0": ["G19gat SA0", "G23gat SA1"],
    }


def test_every_fault_in_exactly_one_class(c17):
    full = build_fault_list(c17)
    fl = collapse(c17, full)
    members = sorted(f for m in fl.classes.values() for f in m)
    assert members == list(range(len(full.faults)))
    assert [f.id for f in fl.faults] == list(fl.classes)  # reps, in order


def test_chain_through_not_keeps_the_input_side():
    # a SA1 == b SA0 (NOT), and b SA0 == c SA0 == y SA0 (AND): one class.
    c = parse_bench("INPUT(a)\nINPUT(c)\nOUTPUT(y)\nb = NOT(a)\ny = AND(b, c)\n")
    fl = collapse(c, build_fault_list(c))
    assert "a SA1" in labels(c, fl)
    for gone in ("b SA0", "c SA0", "y SA0"):
        assert gone not in labels(c, fl)


def test_xor_has_no_equivalences():
    c = parse_bench("INPUT(a)\nINPUT(b)\nOUTPUT(y)\ny = XOR(a, b)\n")
    full = build_fault_list(c)
    assert len(collapse(c, full).faults) == len(full.faults)  # 6, nothing merged


def test_collapse_none_keeps_everything(c17):
    assert len(evaluated_fault_list(c17, "none").faults) == g.UNCOLLAPSED
    assert len(evaluated_fault_list(c17, "equiv").faults) == g.COLLAPSED


# Published equivalence-collapsed counts quoted in spec §4.3.
@pytest.mark.parametrize(
    ("name", "expected"),
    [("c432", 524), ("c499", 758), ("c880", 942), ("c1908", 1879), ("c6288", 7744)],
)
def test_published_counts(name, expected):
    circuit = read_bench(BENCHMARKS / f"{name}.bench")
    assert len(evaluated_fault_list(circuit, "equiv").faults) == expected
