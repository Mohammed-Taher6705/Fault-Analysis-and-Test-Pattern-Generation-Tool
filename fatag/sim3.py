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

from fatag.model import GateType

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
