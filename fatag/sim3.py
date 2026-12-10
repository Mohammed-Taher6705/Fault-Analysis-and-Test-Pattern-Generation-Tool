"""Three-valued (0/1/X) bit-parallel logic simulation, two-rail encoding.

Every net value is a pair of ints (z, o), one bit per pattern:
    z bit k = 1  ->  the net can be 0 in pattern k
    o bit k = 1  ->  the net can be 1 in pattern k

    value  z  o
      0    1  0
      1    0  1
      X    1  1

Inverting a value just swaps the two rails, so no mask is needed.
"""

from __future__ import annotations

from functools import reduce
from operator import and_, or_

from fatag.model import Circuit, GateType, Vector

Rails = tuple[int, int]  # (z, o)


def _xor2(a: Rails, b: Rails) -> Rails:
    """Two-input XOR: 1 if the inputs can differ, 0 if they can be equal."""
    (za, oa), (zb, ob) = a, b
    return (za & zb) | (oa & ob), (oa & zb) | (za & ob)


def eval_gate3(gate_type: GateType, inputs: list[Rails]) -> Rails:
    """Evaluate one gate for all patterns at once; returns (z, o)."""
    zeros = [z for z, _ in inputs]
    ones = [o for _, o in inputs]
    match gate_type:
        case GateType.AND:  # can be 1 if all can be 1; can be 0 if any can be 0
            return reduce(or_, zeros), reduce(and_, ones)
        case GateType.NAND:  # AND with the rails swapped
            return reduce(and_, ones), reduce(or_, zeros)
        case GateType.OR:  # can be 1 if any can be 1; can be 0 if all can be 0
            return reduce(and_, zeros), reduce(or_, ones)
        case GateType.NOR:  # OR with the rails swapped
            return reduce(or_, ones), reduce(and_, zeros)
        case GateType.XOR:  # n-input parity, folded two inputs at a time
            return reduce(_xor2, inputs)
        case GateType.XNOR:
            z, o = reduce(_xor2, inputs)
            return o, z
        case GateType.BUFF:
            return inputs[0]
        case GateType.NOT:
            z, o = inputs[0]
            return o, z
    raise ValueError(f"cannot evaluate gate type {gate_type}")



def pack3(vectors: list[Vector], n_pis: int) -> list[Rails]:
    """Turn vectors ('0'/'1'/'X') into one (z, o) pair per PI.

    Bit k of PI i's rails comes from character i of vector k.
    """
    rails = [(0, 0)] * n_pis
    for k, vector in enumerate(vectors):
        if len(vector.bits) != n_pis:
            raise ValueError(
                f"vector {k} has {len(vector.bits)} bits, expected {n_pis}"
            )
        for i, ch in enumerate(vector.bits):
            z, o = rails[i]
            if ch in "0X":
                z |= 1 << k
            if ch in "1X":
                o |= 1 << k
            rails[i] = (z, o)
    return rails


def unpack3(rails: list[Rails], n_vectors: int) -> list[str]:
    """Inverse of pack3: one '0'/'1'/'X' string per vector."""
    out = []
    for k in range(n_vectors):
        chars = []
        for z, o in rails:
            can0, can1 = (z >> k) & 1, (o >> k) & 1
            chars.append("X" if can0 and can1 else ("0" if can0 else "1"))
        out.append("".join(chars))
    return out


def simulate3_words(circuit: Circuit, pi_rails: list[Rails]) -> list[Rails]:
    """Two-rail value of every net, indexed by net id."""
    values: list[Rails] = [(0, 0)] * len(circuit.nets)
    for net_id, pair in zip(circuit.pis, pi_rails, strict=True):
        values[net_id] = pair
    for gate_id in circuit.topo_order:
        gate = circuit.gates[gate_id]
        ins = [values[n] for n in gate.inputs]
        values[gate.output] = eval_gate3(gate.type, ins)
    return values


def simulate3(circuit: Circuit, vectors: list[Vector]) -> list[str]:
    """PO values ('0'/'1'/'X') for each vector, in declared OUTPUT order."""
    values = simulate3_words(circuit, pack3(vectors, len(circuit.pis)))
    return unpack3([values[po] for po in circuit.pos], len(vectors))
