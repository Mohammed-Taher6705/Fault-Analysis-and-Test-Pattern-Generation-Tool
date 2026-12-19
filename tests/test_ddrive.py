"""D-algorithm D-drive on c17: frontier choices, propagation to a PO."""

from fatag.model import Logic
from tests.test_dalg_state import branch, c17, gate, stem, state_for  # noqa: F401

ZERO, ONE, X, D, DBAR = Logic.ZERO, Logic.ONE, Logic.X, Logic.D, Logic.DBAR


def started(circuit, net, stuck_at):
    s = state_for(circuit, net, stuck_at)
    s.activate()
    assert s.imply()
    return s


def test_drive_choices_nand_sets_side_inputs_to_one(c17):
    s = started(c17, "G10gat", 0)
    g22 = gate(c17, "G22gat")
    assert s.drive_choices(g22) == [[(branch(c17, "G16gat", "G22gat"), ONE)]]


def test_g10_sa0_reaches_g22(c17):
    """G10 = D, side input G16 = 1 gives G22 = NAND(D, 1) = D-bar at a PO."""
    s = started(c17, "G10gat", 0)
    assert s.d_frontier() == [gate(c17, "G22gat")]
    assert s.propagate()
    assert s.values[stem(c17, "G22gat")] == DBAR
    assert s.values[stem(c17, "G16gat")] == ONE  # branch -> stem
    assert s.fault_at_po()
    assert len(s.stack) == 1 and s.stack[0].kind == "drive"
    # what is left for justification (step 4)
    assert set(s.j_frontier()) == {gate(c17, "G10gat"), gate(c17, "G16gat")}


def test_two_frontier_gates_give_two_choices(c17):
    """G11 SA0: D on both branches, so G16 and G19 are both on the frontier."""
    s = started(c17, "G11gat", 0)
    assert set(s.d_frontier()) == {gate(c17, "G16gat"), gate(c17, "G19gat")}
    assert s.d_drive()
    assert len(s.stack[0].choices) == 1  # the other gate, kept for backtracking


def test_empty_frontier_fails(c17):
    s = state_for(c17, "G10gat", 0)  # not activated: no D anywhere
    assert s.d_frontier() == []
    assert not s.d_drive()