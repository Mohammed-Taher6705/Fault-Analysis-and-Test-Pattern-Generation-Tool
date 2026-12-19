"""X-fill of ATPG test cubes: --fill random|zero, repeatable with --seed."""

import random
from pathlib import Path

import pytest

from fatag.atpg import fill_cube, run_atpg
from fatag.model import Config, FaultStatus, Vector
from tests.test_dalg_state import c17  # noqa: F401


def config(**kw):
    return Config(netlist=Path("c17.bench"), **kw)


def test_zero_fill():
    assert fill_cube(Vector("0X1XX"), "zero", random.Random(1)) == Vector("00100")


def test_random_fill_keeps_care_bits_and_is_repeatable():
    cube = Vector("0X1XX" * 4)
    a = fill_cube(cube, "random", random.Random(7))
    b = fill_cube(cube, "random", random.Random(7))
    assert a == b and a.is_complete
    assert all(c == f for c, f in zip(cube.bits, a.bits) if c != "X")


def test_unknown_fill_mode():
    with pytest.raises(ValueError):
        fill_cube(Vector("X"), "ones", random.Random(1))


def test_atpg_vectors_complete_and_repeatable(c17):
    r1 = run_atpg(config(fill="random", seed=3), c17, [])
    r2 = run_atpg(config(fill="random", seed=3), c17, [])
    assert r1.vectors == r2.vectors
    assert all(v.is_complete for v in r1.vectors)
    assert r1.count(FaultStatus.DETECTED) == 22


def test_random_fill_needs_no_more_vectors_than_zero_fill(c17):
    zero = run_atpg(config(fill="zero"), c17, [])
    rand = run_atpg(config(fill="random", seed=1), c17, [])
    assert zero.count(FaultStatus.DETECTED) == rand.count(FaultStatus.DETECTED) == 22
    assert len(rand.vectors) <= len(zero.vectors)  # 7 vs 9 with seed 1