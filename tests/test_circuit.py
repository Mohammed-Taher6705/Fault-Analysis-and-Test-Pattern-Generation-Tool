"""Tests for building the Circuit graph (fan-in, fan-out, PO flags)."""

from pathlib import Path

import pytest

from fatag.model import GateType, Vector
from fatag.parser import parse_bench, read_bench
from fatag.sim2 import simulate
from tests import c17_golden as g

BENCHMARKS = Path(__file__).parent.parent / "benchmarks"


@pytest.fixture
def c17():
    return parse_bench(g.C17_BENCH, "c17")


def test_c17_counts(c17):
    assert len(c17.pis) == g.NUM_PIS
    assert len(c17.pos) == g.NUM_POS
    assert len(c17.gates) == g.NUM_GATES
    assert len(c17.nets) == g.NUM_NETS


def test_c17_pi_and_po_order(c17):
    assert [c17.nets[i].name for i in c17.pis] == g.PIS
    assert [c17.nets[i].name for i in c17.pos] == g.POS
    assert c17.pis == [0, 1, 2, 3, 4]


def test_c17_ids_and_names(c17):
    assert [n.name for n in c17.nets] == g.PIS + [
        "G10gat",
        "G11gat",
        "G16gat",
        "G19gat",
        "G22gat",
        "G23gat",
    ]
    for net in c17.nets:
        assert c17.net_by_name[net.name] == net.id


def test_c17_g11gat(c17):
    net = c17.nets[c17.net_by_name["G11gat"]]
    assert net.id == 6
    assert net.driver == 1
    assert net.sinks == [(2, 1), (3, 0)]  # G16gat pin 1, G19gat pin 0
    assert not net.is_pi and not net.is_po


def test_c17_fan_in(c17):
    gate = c17.gates[1]  # G11gat = NAND(G3gat, G6gat)
    assert gate.type is GateType.NAND
    assert gate.inputs == [c17.net_by_name["G3gat"], c17.net_by_name["G6gat"]]
    assert gate.output == c17.net_by_name["G11gat"]
    assert gate.line_no == 10  # counted in C17_BENCH, comment line included


def test_c17_fanout_and_po_flags(c17):
    for net in c17.nets:
        assert net.fanout == g.FANOUT[net.name], net.name
        assert net.is_po == (net.name in g.POS)
        assert net.is_pi == (net.name in g.PIS)


def test_c17_simulates_like_the_golden_truth_table(c17):
    inputs = list(g.TRUTH_TABLE)
    outputs = simulate(c17, [Vector(b) for b in inputs])
    assert dict(zip(inputs, outputs, strict=True)) == g.TRUTH_TABLE


def test_forward_reference_and_topo_order():
    c = parse_bench("INPUT(a)\nOUTPUT(y)\ny = NOT(t)\nt = NOT(a)\n")
    assert [c.nets[c.gates[i].output].name for i in c.topo_order] == ["t", "y"]


def test_same_net_on_two_pins():
    c = parse_bench("INPUT(a)\nOUTPUT(y)\ny = AND(a, a)\n")
    assert c.nets[0].sinks == [(0, 0), (0, 1)]
    assert c.nets[0].fanout == 2


def test_pi_that_is_also_po():
    c = parse_bench("INPUT(a)\nINPUT(b)\nOUTPUT(a)\nOUTPUT(y)\ny = OR(a, b)\n")
    a = c.nets[0]
    assert a.is_pi and a.is_po
    assert a.fanout == 2  # one gate pin + the PO tap
    assert c.pos == [0, 2]


@pytest.mark.parametrize("path", sorted(BENCHMARKS.glob("*.bench")), ids=str)
def test_every_benchmark_builds(path):
    c = read_bench(path)
    assert c.name == path.stem
    assert sorted(c.topo_order) == list(range(len(c.gates)))
    for gate in c.gates:
        assert c.nets[gate.output].driver == gate.id
        for pin, net_id in enumerate(gate.inputs):
            assert (gate.id, pin) in c.nets[net_id].sinks
