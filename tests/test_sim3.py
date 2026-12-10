"""Tests for the three-valued two-rail gate evaluator in fatag/sim3.py."""

from itertools import product

import pytest

from fatag.model import GateType
from fatag.sim3 import eval_gate3

TWO_VALUED = {
    GateType.AND: lambda bits: int(all(bits)),
    GateType.NAND: lambda bits: 1 - int(all(bits)),
    GateType.OR: lambda bits: int(any(bits)),
    GateType.NOR: lambda bits: 1 - int(any(bits)),
    GateType.XOR: lambda bits: sum(bits) % 2,
    GateType.XNOR: lambda bits: 1 - sum(bits) % 2,
    GateType.NOT: lambda bits: 1 - bits[0],
    GateType.BUFF: lambda bits: bits[0],
}


def reference(gate_type: GateType, values: tuple[str, ...]) -> str:
    """Slow, obvious 0/1/X answer: try every way to replace each X by 0 or 1.

    If all those outputs agree, that is the answer; otherwise it is X.
    """
    choices = [("0", "1") if v == "X" else (v,) for v in values]
    outs = {
        TWO_VALUED[gate_type]([int(c) for c in combo]) for combo in product(*choices)
    }
    return str(outs.pop()) if len(outs) == 1 else "X"


def to_rails(column: list[str]) -> tuple[int, int]:
    """One wire's values over all patterns ('0'/'1'/'X') -> (z, o)."""
    z = o = 0
    for k, v in enumerate(column):
        if v in "0X":
            z |= 1 << k
        if v in "1X":
            o |= 1 << k
    return z, o


def from_rails(z: int, o: int, k: int) -> str:
    """Value of pattern k: '0', '1' or 'X'."""
    can0, can1 = (z >> k) & 1, (o >> k) & 1
    assert can0 or can1, "a value must be able to be at least 0 or 1"
    return "X" if can0 and can1 else ("0" if can0 else "1")


def test_example_from_the_explanation():
    zero, one, x = (1, 0), (0, 1), (1, 1)
    assert eval_gate3(GateType.AND, [zero, x]) == zero  # 0 AND X = 0
    assert eval_gate3(GateType.AND, [one, x]) == x  # 1 AND X = X
    assert eval_gate3(GateType.OR, [one, x]) == one  # 1 OR X = 1
    assert eval_gate3(GateType.NOT, [x]) == x  # NOT X = X


ONE_INPUT = [GateType.NOT, GateType.BUFF]
CASES = [(t, 1) for t in ONE_INPUT] + [
    (t, n) for t in TWO_VALUED if t not in ONE_INPUT for n in (2, 3)
]


@pytest.mark.parametrize(("gate_type", "n_inputs"), CASES)
def test_every_0_1_x_combination(gate_type, n_inputs):
    patterns = list(product("01X", repeat=n_inputs))  # 3**n patterns
    inputs = [to_rails([p[i] for p in patterns]) for i in range(n_inputs)]
    z, o = eval_gate3(gate_type, inputs)  # one call, every pattern
    for k, values in enumerate(patterns):
        assert from_rails(z, o, k) == reference(gate_type, values), values
