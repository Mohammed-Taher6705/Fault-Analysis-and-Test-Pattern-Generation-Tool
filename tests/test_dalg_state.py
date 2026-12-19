"""D-algorithm data structures on c17: trail undo, decision stack, frontiers."""

import pytest

from fatag.dalg import DAlgState
from fatag.faults import fault_id
from fatag.model import Fault, LineKind, Logic
from fatag.parser import parse_bench
from tests.c17_golden import C17_BENCH

ZERO, ONE, X, D, DBAR = Logic.ZERO, Logic.ONE, Logic.X, Logic.D, Logic.DBAR


@pytest.fixture
def c17():
    return parse_bench(C17_BENCH, "c17")


def stem(circuit, name):
    return circuit.stem_line[circuit.net_by_name[name]]


def gate(circuit, name):
    """Gate id of the gate driving net `name`."""
    return circuit.nets[circuit.net_by_name[name]].driver


def branch(circuit, net_name, gate_name):
    """The branch line of `net_name` that feeds the gate driving `gate_name`."""
    target = gate(circuit, gate_name)
    for line in circuit.lines:
        if (
            line.kind is LineKind.BRANCH
            and line.net == circuit.net_by_name[net_name]
            and line.sink[0] == target
        ):
            return line.id
    raise KeyError((net_name, gate_name))


def state_for(circuit, net_name, stuck_at):
    line = stem(circuit, net_name)
    return DAlgState(circuit, Fault(fault_id(line, stuck_at), line, stuck_at))


def test_starts_all_x_with_empty_frontiers(c17):
    s = state_for(c17, "G10gat", 0)
    assert s.values == [X] * 17
    assert s.trail == [] and s.stack == []
    assert s.d_frontier() == [] and s.j_frontier() == []
    assert not s.fault_at_po()


def test_wiring_uses_branches(c17):
    s = state_for(c17, "G10gat", 0)
    g16 = gate(c17, "G16gat")
    assert s.in_lines[g16] == [stem(c17, "G2gat"), branch(c17, "G11gat", "G16gat")]
    assert s.out_line[g16] == stem(c17, "G16gat")
    assert s.po_lines == [stem(c17, "G22gat"), stem(c17, "G23gat")]


def test_undo_restores_old_values(c17):
    s = state_for(c17, "G10gat", 0)
    a, b = stem(c17, "G1gat"), stem(c17, "G3gat")
    s.assign(a, ONE)
    mark = len(s.trail)
    s.assign(b, ZERO)
    s.assign(a, ZERO)  # overwrite: undo must bring back ONE, not X
    s.undo_to(mark)
    assert s.values[a] == ONE and s.values[b] == X
    s.undo_to(0)
    assert s.values == [X] * 17


def test_backtrack_tries_next_choice_then_pops(c17):
    s = state_for(c17, "G10gat", 0)
    a, b = stem(c17, "G1gat"), stem(c17, "G3gat")
    first = s.decide("justify", 0, [[(a, ZERO)], [(b, ZERO)]])
    assert first == [(a, ZERO)]
    s.assign(a, ZERO)
    second = s.backtrack()
    assert second == [(b, ZERO)]
    assert s.values[a] == X  # first choice undone
    s.assign(b, ZERO)
    assert s.backtrack() is None  # no choices left anywhere
    assert s.stack == [] and s.values == [X] * 17


def test_backtrack_skips_exhausted_decisions(c17):
    s = state_for(c17, "G10gat", 0)
    a, b, c = stem(c17, "G1gat"), stem(c17, "G2gat"), stem(c17, "G3gat")
    s.decide("justify", 0, [[(a, ZERO)], [(a, ONE)]])
    s.assign(a, ZERO)
    s.decide("drive", 1, [[(b, ONE)]])  # only one choice
    s.assign(b, ONE)
    s.assign(c, ONE)
    assert s.backtrack() == [(a, ONE)]  # inner decision popped, outer retried
    assert len(s.stack) == 1
    assert s.values == [X] * 17


def test_d_frontier(c17):
    s = state_for(c17, "G10gat", 0)
    s.assign(stem(c17, "G10gat"), D)
    assert s.d_frontier() == [gate(c17, "G22gat")]
    s.assign(stem(c17, "G22gat"), DBAR)  # driven through: gate leaves
    assert s.d_frontier() == []
    assert s.fault_at_po()


def test_j_frontier(c17):
    s = state_for(c17, "G1gat", 0)
    g22 = gate(c17, "G22gat")
    s.assign(stem(c17, "G22gat"), ZERO)
    assert s.j_frontier() == [g22]  # NAND output 0 needs both inputs 1
    s.assign(stem(c17, "G10gat"), ONE)
    assert set(s.j_frontier()) == {g22, gate(c17, "G10gat")}
    # G16gat fans out, so G22gat reads its branch, not the stem. Copying
    # the stem value onto the branches is implication's job (Step 3).
    s.assign(branch(c17, "G16gat", "G22gat"), ONE)
    assert s.j_frontier() == [gate(c17, "G10gat")]


def test_fault_on_gate_output_needs_good_value(c17):
    """G10gat s-a-0 shows D at the site, which needs good value 1 (an input 0)."""
    s = state_for(c17, "G10gat", 0)
    g10 = gate(c17, "G10gat")
    s.assign(stem(c17, "G10gat"), D)
    assert s.j_frontier() == [g10]
    s.assign(stem(c17, "G1gat"), ZERO)
    assert s.implied_output(g10) == D
    assert s.j_frontier() == []

def test_activate_gate_output_fault(c17):
    s = state_for(c17, "G10gat", 0)
    s.activate()
    assert s.values[stem(c17, "G10gat")] == D
    assert s.d_frontier() == [gate(c17, "G22gat")]
    assert s.j_frontier() == [gate(c17, "G10gat")]
    assert s.stack == []  # forced, not a decision


def test_activate_branch_fault_sets_stem_good_value(c17):
    line = branch(c17, "G11gat", "G16gat")
    s = DAlgState(c17, Fault(fault_id(line, 1), line, 1))
    s.activate()
    assert s.values[line] == DBAR
    assert s.values[stem(c17, "G11gat")] == ZERO
    assert s.values[branch(c17, "G11gat", "G19gat")] == X  # implication's job
    assert s.d_frontier() == [gate(c17, "G16gat")]
    assert s.j_frontier() == [gate(c17, "G11gat")]


def test_activate_pi_fault_needs_no_justification(c17):
    s = state_for(c17, "G1gat", 1)
    s.activate()
    assert s.values[stem(c17, "G1gat")] == DBAR
    assert s.d_frontier() == [gate(c17, "G10gat")]
    assert s.j_frontier() == []
    s.undo_to(0)
    assert s.values == [X] * 17
