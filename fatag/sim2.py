"""Two-valued bit-parallel logic simulation.

Every net value is a Python int used as a bit-vector: bit k holds the
net's value (0 or 1) under pattern k. One bitwise operation on two ints
therefore evaluates a gate for every pattern at once.
"""

from __future__ import annotations

from functools import reduce
from operator import and_, or_, xor

from fatag.model import Circuit, GateType, Vector


def eval_gate(gate_type: GateType, inputs: list[int], mask: int) -> int:
    """Evaluate one gate for all patterns at once.

    inputs: one bit-vector per input pin, in pin order.
    mask:   (1 << number_of_patterns) - 1, i.e. one 1-bit per pattern.
            Used to invert with `x ^ mask`, because Python's `~x` gives
            a negative number instead of flipping only our bits.
    """
    match gate_type:
        case GateType.AND:
            return reduce(and_, inputs)
        case GateType.NAND:
            return reduce(and_, inputs) ^ mask
        case GateType.OR:
            return reduce(or_, inputs)
        case GateType.NOR:
            return reduce(or_, inputs) ^ mask
        case GateType.XOR:  # n-input parity: 1 when an odd number of 1s
            return reduce(xor, inputs)
        case GateType.XNOR:
            return reduce(xor, inputs) ^ mask
        case GateType.BUFF:
            return inputs[0]
        case GateType.NOT:
            return inputs[0] ^ mask
    raise ValueError(f"cannot evaluate gate type {gate_type}")



def pack(vectors: list[Vector], n_pis: int) -> list[int]:
    """Turn a list of vectors into one bit-vector per PI.

    Bit k of word i is character i of vector k. Vectors must be complete
    (only '0'/'1'): X needs the three-valued simulator.
    """
    words = [0] * n_pis
    for k, vector in enumerate(vectors):
        if len(vector.bits) != n_pis:
            raise ValueError(
                f"vector {k} has {len(vector.bits)} bits, expected {n_pis}"
            )
        if not vector.is_complete:
            raise ValueError(f"vector {k} contains X; use the three-valued simulator")
        for i, ch in enumerate(vector.bits):
            if ch == "1":
                words[i] |= 1 << k
    return words


def unpack(words: list[int], n_vectors: int) -> list[str]:
    """Inverse of pack: one '0'/'1' string per vector, one char per word."""
    return ["".join(str((w >> k) & 1) for w in words) for k in range(n_vectors)]


def simulate_words(circuit: Circuit, pi_words: list[int], mask: int) -> list[int]:
    """Bit-parallel value of every net, indexed by net id."""
    values = [0] * len(circuit.nets)
    for net_id, word in zip(circuit.pis, pi_words, strict=True):
        values[net_id] = word
    for gate_id in circuit.topo_order:
        gate = circuit.gates[gate_id]
        ins = [values[n] for n in gate.inputs]
        values[gate.output] = eval_gate(gate.type, ins, mask)
    return values


def simulate(circuit: Circuit, vectors: list[Vector]) -> list[str]:
    """PO values for each vector, in declared OUTPUT order (FR2)."""
    mask = (1 << len(vectors)) - 1
    values = simulate_words(circuit, pack(vectors, len(circuit.pis)), mask)
    return unpack([values[po] for po in circuit.pos], len(vectors))
