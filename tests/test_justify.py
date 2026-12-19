"""D-algorithm justification on c17: J-frontier back to the PIs, test cubes."""

from fatag.dalg import DAlgState
from fatag.faults import evaluated_fault_list
from fatag.faultsim import fault_simulate
from fatag.model import FaultList, Logic, Vector
from tests.test_dalg_state import branch, c17, gate, stem, state_for  # noqa: F401

ZERO, ONE, X, D, DBAR = Logic.ZERO, Logic.ONE, Logic.X, Logic.D, Logic.DBAR


def run(s):
    s.activate()
    return s.imply() and s.propagate() and s.justify_all()


def test_justify_choices_nand_output_one(c17):
    """G10 = NAND(G1, G3) good 1: either input at 0 is a way."""
    s = state_for(c17, "G10gat", 0)
    s.activate()
    assert s.justify_choices(gate(c17, "G10gat")) == [
        [(stem(c17, "G1gat"), ZERO)],
        [(branch(c17, "G3gat", "G10gat"), ZERO)],
    ]


def test_g10_sa0_cube(c17):
    """After D-drive the PIs are all X; justification gives 00XXX."""
    s = state_for(c17, "G10gat", 0)
    s.activate()
    assert s.imply() and s.propagate()
    assert s.test_cube() == Vector("XXXXX")
    assert set(s.j_frontier()) == {gate(c17, "G10gat"), gate(c17, "G16gat")}
    assert s.justify_all()
    assert s.j_frontier() == []
    assert s.test_cube() == Vector("00XXX")


def test_every_c17_cube_detects_its_fault(c17):
    """Cross-check with the fault simulator: each cube, X-filled with 0."""
    for fault in evaluated_fault_list(c17, "equiv").faults:
        s = DAlgState(c17, fault)
        assert run(s), fault
        vec = Vector(s.test_cube().bits.replace("X", "0"))
        one = FaultList(faults=[fault], collapsed=False)
        assert fault_simulate(c17, one, [vec])[fault.id] == [0], fault