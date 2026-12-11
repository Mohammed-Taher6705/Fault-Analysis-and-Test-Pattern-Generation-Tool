"""Tests for stems and branches (fault sites, spec §4.1 and §4.2)."""

from pathlib import Path

import pytest

from fatag.model import LineKind
from fatag.parser import parse_bench, read_bench
from tests import c17_golden as g

BENCHMARKS = Path(__file__).parent.parent / "benchmarks"


def labels(circuit):
    return [line.label(circuit) for line in circuit.lines]


def test_c17_line_counts():
    c = parse_bench(g.C17_BENCH, "c17")
    branches = [ln for ln in c.lines if ln.kind is not LineKind.STEM]
    assert len(c.lines) == g.NUM_LINES
    assert len(branches) == g.NUM_BRANCHES
    stems_with_branches = sorted({c.nets[ln.net].name for ln in branches})
    assert stems_with_branches == sorted(g.STEMS_WITH_BRANCHES)


def test_c17_line_order_and_labels():
    c = parse_bench(g.C17_BENCH, "c17")
    assert labels(c) == [
        "G1gat",
        "G2gat",
        "G3gat",
        "G3gat->G10gat",
        "G3gat->G11gat",
        "G6gat",
        "G7gat",
        "G10gat",
        "G11gat",
        "G11gat->G16gat",
        "G11gat->G19gat",
        "G16gat",
        "G16gat->G22gat",
        "G16gat->G23gat",
        "G19gat",
        "G22gat",
        "G23gat",
    ]


def test_ids_and_stem_line():
    c = parse_bench(g.C17_BENCH, "c17")
    assert [ln.id for ln in c.lines] == list(range(len(c.lines)))
    for net in c.nets:
        stem = c.lines[c.stem_line[net.id]]
        assert stem.kind is LineKind.STEM and stem.net == net.id


def test_same_net_on_two_pins():
    c = parse_bench("INPUT(a)\nOUTPUT(y)\ny = AND(a, a)\n")
    assert labels(c) == ["a", "a->y pin 0", "a->y pin 1", "y"]
    assert [ln.sink for ln in c.lines[1:3]] == [(0, 0), (0, 1)]


def test_po_tap_is_a_branch():
    # a feeds gate y AND is a PO: fanout 2, so stem + branch + PO branch
    c = parse_bench("INPUT(a)\nINPUT(b)\nOUTPUT(a)\nOUTPUT(y)\ny = OR(a, b)\n")
    assert labels(c) == ["a", "a->y", "a->PO", "b", "y"]
    assert c.lines[2].kind is LineKind.PO_BRANCH
    assert c.lines[2].sink is None


def test_fanout_one_has_no_branches():
    c = parse_bench("INPUT(a)\nOUTPUT(y)\ny = NOT(a)\n")
    assert labels(c) == ["a", "y"]


@pytest.mark.parametrize("path", sorted(BENCHMARKS.glob("*.bench")), ids=str)
def test_lines_equal_nets_plus_branches(path):
    c = read_bench(path)
    branches = sum(n.fanout for n in c.nets if n.fanout > 1)
    assert len(c.lines) == len(c.nets) + branches  # §8.3 consistency rule
