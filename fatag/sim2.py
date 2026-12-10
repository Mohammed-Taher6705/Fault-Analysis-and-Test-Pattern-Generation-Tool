"""Two-valued bit-parallel logic simulation.

Every net value is a Python int used as a bit-vector: bit k holds the
net's value (0 or 1) under pattern k. One bitwise operation on two ints
therefore evaluates a gate for every pattern at once.
"""

from __future__ import annotations

from functools import reduce
from operator import and_, or_, xor

from fatag.model import GateType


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
