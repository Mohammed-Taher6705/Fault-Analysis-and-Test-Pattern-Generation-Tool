"""D-algorithm implication on c17: forward, backward, fanout, conflicts."""

from fatag.dalg import DAlgState
from fatag.faults import fault_id
from fatag.model import Fault, Logic
from tests.test_dalg_state import branch, c17, stem, state_for  # noqa: F401

ZERO, ONE, X, D, DBAR = Logic.ZERO, Logic.ONE, Logic.X, Logic.D, Logic.DBAR


def test_imply_after_branch_activation(c17):
    """G11gat->G16gat SA1: stem G11 = 0 forces G3 = G6 = 1 and G19 = 1."""
    line = branch(c17, "G11gat", "G16gat")
    s = DAlgState(c17, Fault(fault_id(line, 1), line, 1))
    s.activate()
    assert s.imply()
    v = s.values
    assert v[branch(c17, "G11gat", "G19gat")] == ZERO  # stem -> branch
    assert v[stem(c17, "G19gat")] == ONE  # forward: NAND(0, X) = 1
    assert v[branch(c17, "G3gat", "G11gat")] == ONE  # backward: NAND out 0
    assert v[stem(c17, "G6gat")] == ONE
    assert v[stem(c17, "G3gat")] == ONE  # branch -> stem
    assert v[branch(c17, "G3gat", "G10gat")] == ONE  # stem -> other branch
    assert v[line] == DBAR and v[stem(c17, "G11gat")] == ZERO
    assert s.j_frontier() == []  # G11 is justified by its inputs now


def test_imply_detects_unactivated_fault(c17):
    """G10gat SA0 needs good 1 at G10; G1 = G3 = 1 gives 0: conflict."""
    s = state_for(c17, "G10gat", 0)
    s.activate()
    assert s.imply()
    s.set_value(stem(c17, "G1gat"), ONE)
    s.set_value(stem(c17, "G3gat"), ONE)
    assert not s.imply()
    s.undo_to(0)
    assert s.values == [X] * 17 and s.pending == []


def test_imply_last_input_forced(c17):
    """NAND output 1 with one input already 1: the other must be 0."""
    s = state_for(c17, "G1gat", 1)  # fault away from G23
    s.set_value(stem(c17, "G23gat"), ONE)
    s.set_value(stem(c17, "G19gat"), ONE)
    assert s.imply()
    assert s.values[stem(c17, "G16gat")] == ZERO


def test_set_value_conflict(c17):
    s = state_for(c17, "G1gat", 1)
    a = stem(c17, "G2gat")
    assert s.set_value(a, ONE)
    assert s.set_value(a, ONE)  # same value: fine
    assert s.set_value(a, X)  # X changes nothing
    assert not s.set_value(a, ZERO)
    assert s.values[a] == ONE