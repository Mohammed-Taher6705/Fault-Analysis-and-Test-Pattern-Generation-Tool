"""Tests for the bit-parallel gate evaluator in fatag/sim2.py."""

import pytest

from fatag.model import GateType
from fatag.sim2 import eval_gate

# Plain one-pattern-at-a-time truth tables to compare against.
REFERENCE = {
    GateType.AND: lambda bits: int(all(bits)),
    GateType.NAND: lambda bits: 1 - int(all(bits)),
    GateType.OR: lambda bits: int(any(bits)),
    GateType.NOR: lambda bits: 1 - int(any(bits)),
    GateType.XOR: lambda bits: sum(bits) % 2,
    GateType.XNOR: lambda bits: 1 - sum(bits) % 2,
}


def all_patterns(n_inputs: int) -> tuple[list[int], int, int]:
    """Pack every input combination into one word per input.

    Pattern k gives input i the value of bit i of k, so 2**n patterns
    cover the whole truth table. Returns (words, mask, n_patterns).
    """
    n_patterns = 2**n_inputs
    words = []
    for i in range(n_inputs):
        word = 0
        for k in range(n_patterns):
            word |= ((k >> i) & 1) << k
        words.append(word)
    return words, (1 << n_patterns) - 1, n_patterns


def bit(word: int, k: int) -> int:
    return (word >> k) & 1


def test_example_from_the_explanation():
    # G1 = 1100, G3 = 1010 -> AND = 1000, for 4 patterns at once
    assert eval_gate(GateType.AND, [0b1100, 0b1010], 0b1111) == 0b1000


@pytest.mark.parametrize("gate_type", list(REFERENCE))
@pytest.mark.parametrize("n_inputs", [2, 3, 4])
def test_multi_input_gates_match_truth_table(gate_type, n_inputs):
    words, mask, n_patterns = all_patterns(n_inputs)
    out = eval_gate(gate_type, words, mask)
    for k in range(n_patterns):
        bits = [bit(w, k) for w in words]
        assert bit(out, k) == REFERENCE[gate_type](bits), (gate_type, bits)


def test_not_and_buff():
    word, mask = 0b0110, 0b1111
    assert eval_gate(GateType.NOT, [word], mask) == 0b1001
    assert eval_gate(GateType.BUFF, [word], mask) == 0b0110


@pytest.mark.parametrize("gate_type", [GateType.NOT, GateType.NAND, GateType.NOR])
def test_inverting_gates_stay_inside_the_mask(gate_type):
    # This is what `~x` would get wrong: the result must never be negative
    # or have bits set above the last pattern.
    words, mask, _ = all_patterns(2)
    out = eval_gate(gate_type, words[: 1 if gate_type is GateType.NOT else 2], mask)
    assert 0 <= out <= mask
