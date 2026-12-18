"""Tests for fatag/faultsim.py (FR4).

The reference is a deliberately slow serial simulator written here from
scratch (one vector, one fault, plain 0/1, no cones, no bit tricks), so a
bug in the parallel code cannot hide in the reference too.
"""

import random
from pathlib import Path

import pytest

from fatag.faults import evaluated_fault_list, fault_label
from fatag.faultsim import (
    ConeCache,
    detect_word,
    detected_ids,
    fanout_cone,
    fault_simulate,
    set_bits,
)
from fatag.model import LineKind, Vector
from fatag.parser import parse_bench, read_bench
from fatag.sim2 import eval_gate, pack, simulate_words
from tests import c17_golden as g

BENCHMARKS = Path(__file__).parent.parent / "benchmarks"
ALL_C17 = [Vector(format(i, "05b")) for i in range(32)]  # G1gat is the left bit

# c17, collapsed list, all 32 vectors, no dropping:
# fault -> (number of detecting vectors, first detecting vector).
# Hand-check example: G1gat SA0 with 10100 makes G10gat 1 instead of 0,
# G16gat is 1, so G22gat is 0 instead of 1.
C17_DETECTION = {
    "G1gat SA0": (6, "10100"),
    "G1gat SA1": (6, "00100"),
    "G2gat SA0": (11, "01000"),
    "G2gat SA1": (11, "00000"),
    "G3gat SA0": (9, "00111"),
    "G3gat SA1": (9, "00011"),
    "G3gat->G10gat SA1": (4, "10000"),
    "G3gat->G11gat SA0": (6, "00111"),
    "G3gat->G11gat SA1": (6, "00011"),
    "G6gat SA1": (6, "00101"),
    "G7gat SA1": (6, "00000"),
    "G10gat SA0": (14, "00000"),
    "G11gat SA0": (18, "00001"),
    "G11gat->G16gat SA1": (4, "01110"),
    "G11gat->G19gat SA0": (6, "00001"),
    "G11gat->G19gat SA1": (4, "00111"),
    "G16gat SA0": (19, "00000"),
    "G16gat->G22gat SA1": (10, "01000"),
    "G16gat->G23gat SA0": (14, "00000"),
    "G16gat->G23gat SA1": (6, "01000"),
    "G22gat SA0": (18, "01000"),
    "G23gat SA0": (18, "00001"),
}


def serial_outputs(circuit, bits, fault=None):
    """PO values for one vector, with at most one fault injected."""
    line = circuit.lines[fault.line] if fault else None

    def seen(net, gate_id=None, pin=None):
        if line is not None:
            if line.kind is LineKind.STEM and line.net == net:
                return fault.stuck_at
            if line.kind is LineKind.BRANCH and line.sink == (gate_id, pin):
                return fault.stuck_at
        return value[net]

    value = dict(zip(circuit.pis, (int(b) for b in bits), strict=True))
    for gate_id in circuit.topo_order:
        gate = circuit.gates[gate_id]
        ins = [seen(n, gate_id, p) for p, n in enumerate(gate.inputs)]
        value[gate.output] = eval_gate(gate.type, ins, 1)
    outs = []
    for po in circuit.pos:
        if line is not None and line.kind is LineKind.PO_BRANCH and line.net == po:
            outs.append(fault.stuck_at)
        else:
            outs.append(seen(po))
    return outs


def serial_detections(circuit, fault_list, vectors):
    good = [serial_outputs(circuit, v.bits) for v in vectors]
    return {
        f.id: [
            i
            for i, v in enumerate(vectors)
            if serial_outputs(circuit, v.bits, f) != good[i]
        ]
        for f in fault_list.faults
    }


@pytest.fixture
def c17():
    return parse_bench(g.C17_BENCH, "c17")


def gate_of(circuit, net_name):
    return circuit.nets[circuit.net_by_name[net_name]].driver


def find_fault(circuit, fault_list, label):
    return next(f for f in fault_list.faults if fault_label(f, circuit) == label)


def test_fanout_cone_c17(c17):
    cone = fanout_cone(c17, [gate_of(c17, "G11gat")])
    names = [c17.nets[c17.gates[gid].output].name for gid in cone]
    assert names == ["G11gat", "G16gat", "G19gat", "G22gat", "G23gat"]


def test_set_bits():
    assert set_bits(0b10110, 64) == [65, 66, 68]
    assert set_bits(0, 0) == []


def test_branch_fault_example(c17):
    fl = evaluated_fault_list(c17, "equiv")
    f = find_fault(c17, fl, "G3gat->G11gat SA0")
    det = fault_simulate(c17, fl, [Vector("00111"), Vector("00000")], drop=False)
    assert det[f.id] == [0]  # 00000 has G3gat = 0, so SA0 is not activated


def test_not_activated_gives_zero(c17):
    fl = evaluated_fault_list(c17, "equiv")
    f = find_fault(c17, fl, "G1gat SA0")
    good = simulate_words(c17, pack([Vector("00000")], 5), 1)
    assert detect_word(c17, f, good, 1, ConeCache(c17)) == 0


@pytest.mark.parametrize("mode", ["equiv", "none"])
@pytest.mark.parametrize("block", [1, 7, 64])
def test_c17_matches_serial(c17, mode, block):
    fl = evaluated_fault_list(c17, mode)
    assert fault_simulate(c17, fl, ALL_C17, drop=False, block=block) == (
        serial_detections(c17, fl, ALL_C17)
    )


def test_c17_detection_table(c17):
    fl = evaluated_fault_list(c17, "equiv")
    det = fault_simulate(c17, fl, ALL_C17, drop=False)
    table = {
        fault_label(f, c17): (len(det[f.id]), ALL_C17[det[f.id][0]].bits)
        for f in fl.faults
    }
    assert table == C17_DETECTION


def test_every_fault_has_an_entry(c17):
    fl = evaluated_fault_list(c17, "equiv")
    assert set(fault_simulate(c17, fl, [])) == {f.id for f in fl.faults}


@pytest.mark.parametrize("name", ["c432"])
def test_benchmark_matches_serial(name):
    circuit = read_bench(BENCHMARKS / f"{name}.bench")
    fl = evaluated_fault_list(circuit, "equiv")
    rng = random.Random(1)
    vectors = [
        Vector("".join(rng.choice("01") for _ in circuit.pis)) for _ in range(20)
    ]
    assert fault_simulate(circuit, fl, vectors, drop=False) == serial_detections(
        circuit, fl, vectors
    )


# ---------------------------------------------------------------------------
# Fault dropping and --no-drop
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("block", [1, 5, 64])
def test_drop_keeps_only_the_first_vector(c17, block):
    fl = evaluated_fault_list(c17, "equiv")
    dropped = fault_simulate(c17, fl, ALL_C17, drop=True, block=block)
    full = fault_simulate(c17, fl, ALL_C17, drop=False, block=block)
    assert detected_ids(dropped) == detected_ids(full)
    for fault_id, hits in full.items():
        assert dropped[fault_id] == hits[:1]  # first detecting vector, or []


def test_drop_is_the_default(c17):
    fl = evaluated_fault_list(c17, "equiv")
    assert fault_simulate(c17, fl, ALL_C17) == fault_simulate(
        c17, fl, ALL_C17, drop=True
    )


def test_c17_first_vectors_with_dropping(c17):
    fl = evaluated_fault_list(c17, "equiv")
    det = fault_simulate(c17, fl, ALL_C17, drop=True)
    first = {fault_label(f, c17): ALL_C17[det[f.id][0]].bits for f in fl.faults}
    assert first == {label: vec for label, (_n, vec) in C17_DETECTION.items()}


def test_dropped_fault_is_not_simulated_again(c17, monkeypatch):
    """With block=1 every vector is its own block, so we can count calls."""
    import fatag.faultsim as fs

    fl = evaluated_fault_list(c17, "equiv")
    calls = {"drop": 0, "nodrop": 0}
    real = fs.detect_word

    def counting(key):
        def wrapper(*args):
            calls[key] += 1
            return real(*args)

        return wrapper

    monkeypatch.setattr(fs, "detect_word", counting("drop"))
    fs.fault_simulate(c17, fl, ALL_C17, drop=True, block=1)
    monkeypatch.setattr(fs, "detect_word", counting("nodrop"))
    fs.fault_simulate(c17, fl, ALL_C17, drop=False, block=1)
    assert calls["nodrop"] == len(fl.faults) * len(ALL_C17)  # 22 x 32
    assert calls["drop"] < calls["nodrop"]


def test_stops_early_when_everything_is_dropped(c17):
    fl = evaluated_fault_list(c17, "equiv")
    det = fault_simulate(c17, fl, ALL_C17 * 10, drop=True, block=32)
    assert max(hits[0] for hits in det.values()) < 32  # all found in block 1
