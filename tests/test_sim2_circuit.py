"""Tests for whole-circuit simulation in fatag/sim2.py.

The parser is not written yet, so c17 is built by hand here. Once the
parser exists, add a test that parses c17.bench and checks the same table.
"""

import pytest

from fatag.model import Circuit, Gate, GateType, Net, Vector
from fatag.sim2 import pack, simulate, unpack
from tests import c17_golden as g

# (output, type, inputs) in netlist order, from spec §5.1
C17_GATES = [
    ("G10gat", GateType.NAND, ["G1gat", "G3gat"]),
    ("G11gat", GateType.NAND, ["G3gat", "G6gat"]),
    ("G16gat", GateType.NAND, ["G2gat", "G11gat"]),
    ("G19gat", GateType.NAND, ["G11gat", "G7gat"]),
    ("G22gat", GateType.NAND, ["G10gat", "G16gat"]),
    ("G23gat", GateType.NAND, ["G16gat", "G19gat"]),
]


def build_c17() -> Circuit:
    """Just enough of a Circuit for simulation: nets, gates, PIs, POs, order."""
    names = g.PIS + [out for out, _, _ in C17_GATES]
    ids = {name: i for i, name in enumerate(names)}
    nets = [Net(id=i, name=n, driver=None, is_pi=True) for i, n in enumerate(g.PIS)]
    gates = []
    for gate_id, (out, gtype, ins) in enumerate(C17_GATES):
        nets.append(Net(id=ids[out], name=out, driver=gate_id, is_po=out in g.POS))
        gates.append(Gate(gate_id, gtype, [ids[n] for n in ins], ids[out], line_no=0))
    return Circuit(
        name="c17",
        nets=nets,
        gates=gates,
        pis=[ids[n] for n in g.PIS],
        pos=[ids[n] for n in g.POS],
        net_by_name=ids,
        topo_order=list(range(len(gates))),  # netlist order is already by level
    )


def test_pack_puts_vector_k_in_bit_k():
    # vector 0 = "10", vector 1 = "11", vector 2 = "01"
    words = pack([Vector("10"), Vector("11"), Vector("01")], 2)
    assert words == [0b011, 0b110]  # PI0 is 1 in vectors 0,1; PI1 in 1,2


def test_unpack_is_the_inverse_of_pack():
    bits = ["10110", "00001", "11111"]
    assert unpack(pack([Vector(b) for b in bits], 5), 3) == bits


def test_c17_all_32_patterns_in_one_pass():
    inputs = list(g.TRUTH_TABLE)
    outputs = simulate(build_c17(), [Vector(b) for b in inputs])
    assert dict(zip(inputs, outputs, strict=True)) == g.TRUTH_TABLE


def test_c17_single_vector():
    assert simulate(build_c17(), [Vector("10100")]) == ["10"]


def test_rejects_wrong_width_and_x():
    with pytest.raises(ValueError):
        pack([Vector("101")], 5)
    with pytest.raises(ValueError):
        pack([Vector("10X00")], 5)
