"""Tests for the five-valued algebra in fatag/logic5.py."""

from itertools import product

import pytest

from fatag.logic5 import FAULTY, GOOD, PAIR_TO_VALUE, eval_gate5
from fatag.model import GateType, Logic

ZERO, ONE, X, D, DBAR = Logic.ZERO, Logic.ONE, Logic.X, Logic.D, Logic.DBAR
ALL5 = [ZERO, ONE, X, D, DBAR]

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


def slow_3valued(gate_type: GateType, values: list[Logic]) -> Logic:
    """Try every 0/1 for each X; if all outputs agree that is the answer."""
    choices = [(0, 1) if v is X else (int(v),) for v in values]
    outs = {TWO_VALUED[gate_type](list(c)) for c in product(*choices)}
    return Logic(outs.pop()) if len(outs) == 1 else X


def reference(gate_type: GateType, values: tuple[Logic, ...]) -> Logic:
    """Independent of sim3: good and faulty circuits worked out the slow way."""
    good = slow_3valued(gate_type, [GOOD[v] for v in values])
    faulty = slow_3valued(gate_type, [FAULTY[v] for v in values])
    return PAIR_TO_VALUE.get((good, faulty), X)


@pytest.mark.parametrize(
    ("gate_type", "inputs", "expected"),
    [
        (GateType.AND, [D, ONE], D),  # D passes through: path sensitised
        (GateType.AND, [D, ZERO], ZERO),  # a controlling 0 blocks it
        (GateType.AND, [D, DBAR], ZERO),  # D and D' cancel
        (GateType.AND, [D, D], D),
        (GateType.AND, [D, X], X),
        (GateType.OR, [D, DBAR], ONE),
        (GateType.OR, [D, ZERO], D),
        (GateType.NAND, [D, ONE], DBAR),  # inverting gates flip D
        (GateType.NOR, [DBAR, ZERO], D),
        (GateType.NOT, [D], DBAR),
        (GateType.BUFF, [DBAR], DBAR),
        (GateType.XOR, [D, ONE], DBAR),
        (GateType.XOR, [D, D], ZERO),
        (GateType.XNOR, [D, DBAR], ZERO),
    ],
)
def test_textbook_cases(gate_type, inputs, expected):
    assert eval_gate5(gate_type, inputs) == expected


ONE_INPUT = [GateType.NOT, GateType.BUFF]
CASES = [(t, 1) for t in ONE_INPUT] + [
    (t, n) for t in TWO_VALUED if t not in ONE_INPUT for n in (2, 3)
]


@pytest.mark.parametrize(("gate_type", "n_inputs"), CASES)
def test_every_combination_of_five_values(gate_type, n_inputs):
    for values in product(ALL5, repeat=n_inputs):  # up to 5**3 = 125 cases
        assert eval_gate5(gate_type, list(values)) == reference(gate_type, values)
