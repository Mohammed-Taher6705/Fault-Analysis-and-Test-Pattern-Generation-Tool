"""Tests for whole-circuit three-valued simulation in fatag/sim3.py."""

from itertools import product

from fatag.model import Vector
from fatag.sim3 import pack3, simulate3, unpack3
from tests import c17_golden as g
from tests.test_sim2_circuit import build_c17


def test_pack3_unpack3_round_trip():
    bits = ["10X10", "XXXXX", "01100"]
    assert unpack3(pack3([Vector(b) for b in bits], 5), 3) == bits


def test_c17_without_x_matches_two_valued_truth_table():
    inputs = list(g.TRUTH_TABLE)
    outputs = simulate3(build_c17(), [Vector(b) for b in inputs])
    assert dict(zip(inputs, outputs, strict=True)) == g.TRUTH_TABLE


def test_c17_example_with_x():
    # G1=1, G3=1 -> G10=0 -> G22 = NAND(0, ...) = 1 whatever the Xs are.
    # G23 depends on the unknown inputs, so it stays X.
    assert simulate3(build_c17(), [Vector("1X1XX")]) == ["1X"]
    assert simulate3(build_c17(), [Vector("XXXXX")]) == ["XX"]


def test_c17_known_outputs_are_never_wrong():
    # Every one of the 3**5 = 243 vectors in one pass. Wherever simulate3
    # says 0 or 1, every way of filling in the Xs must really give that value.
    vectors = ["".join(p) for p in product("01X", repeat=5)]
    outputs = simulate3(build_c17(), [Vector(v) for v in vectors])
    for vec, out in zip(vectors, outputs, strict=True):
        choices = [("0", "1") if c == "X" else (c,) for c in vec]
        for fill in product(*choices):
            exact = g.TRUTH_TABLE["".join(fill)]
            for po in range(2):
                assert out[po] in ("X", exact[po]), (vec, fill)
