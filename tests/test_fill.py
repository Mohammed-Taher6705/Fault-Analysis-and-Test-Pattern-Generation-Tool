"""Tests for X-fill in fatag/vectors.py (--fill random|zero, §5.2)."""

import pytest

from fatag.model import Vector
from fatag.vectors import fill_vectors

WITH_X = [Vector("1X0X"), Vector("XXXX"), Vector("0101")]


def test_zero_fill():
    assert fill_vectors(WITH_X, "zero", 1) == [
        Vector("1000"),
        Vector("0000"),
        Vector("0101"),
    ]


def test_random_fill_only_changes_x_positions():
    for before, after in zip(WITH_X, fill_vectors(WITH_X, "random", 1), strict=True):
        assert after.is_complete
        for b, a in zip(before.bits, after.bits, strict=True):
            if b != "X":
                assert a == b


def test_random_fill_is_reproducible():
    assert fill_vectors(WITH_X, "random", 7) == fill_vectors(WITH_X, "random", 7)


def test_random_fill_depends_on_seed():
    many = [Vector("X" * 32)]
    assert fill_vectors(many, "random", 1) != fill_vectors(many, "random", 2)


def test_complete_vectors_pass_through():
    done = [Vector("0101"), Vector("1111")]
    assert fill_vectors(done, "random", 1) == done
    assert fill_vectors(done, "zero", 1) == done


def test_empty_list():
    assert fill_vectors([], "random", 1) == []


def test_unknown_fill_mode():
    with pytest.raises(ValueError):
        fill_vectors(WITH_X, "ones", 1)
