"""D-algorithm search state (spec §2): line values, decision stack, frontiers.

Data structures and the search itself: activation, implication, D-drive,
justification and backtracking, with a backtrack limit and a CPU deadline.

Values live on lines, not nets, because a fault can sit on a fanout branch:
then the stem is 1 while that one branch carries D.

Undo works with a trail. Every assign() records (line, old value) on the
trail. A decision remembers how long the trail was when it was made, so
backtracking pops the trail back to that length and the state is exactly
what it was before the decision. Nothing is ever copied.
"""

from __future__ import annotations

import itertools
import math
import time
from dataclasses import dataclass, field

from fatag.faults import CONTROLLING, gate_input_lines
from fatag.logic5 import GOOD, PAIR_TO_VALUE, eval_gate5
from fatag.model import Circuit, Fault, FaultStatus, GateType, LineKind, Logic, Vector

X = Logic.X

FAULT_EFFECT = (Logic.D, Logic.DBAR)


class DAlgState:
    """Everything the search changes for one target fault."""

    def __init__(self, circuit: Circuit, fault: Fault) -> None:
        self.circuit = circuit
        self.fault = fault
        self.values: list[Logic] = [X] * len(circuit.lines)
        self.trail: list[tuple[int, Logic]] = []  # (line id, old value)
        self.stack: list[Decision] = []

        # Wiring, computed once: which line each gate reads and drives.
        pin_line = gate_input_lines(circuit)
        self.in_lines: list[list[int]] = [
            [pin_line[(g.id, pin)] for pin in range(len(g.inputs))]
            for g in circuit.gates
        ]
        self.out_line: list[int] = [circuit.stem_line[g.output] for g in circuit.gates]
        self.po_lines: list[int] = [_po_line(circuit, net) for net in circuit.pos]

        # Wiring for implication: each line's stem, each stem's branches,
        # and the gates that read or drive each line.
        n = len(circuit.lines)
        self.stem_of: list[int] = [circuit.stem_line[ln.net] for ln in circuit.lines]
        self.branches: list[list[int]] = [[] for _ in range(n)]
        for ln in circuit.lines:
            if ln.kind is not LineKind.STEM:
                self.branches[self.stem_of[ln.id]].append(ln.id)
        self.gates_on: list[list[int]] = [[] for _ in range(n)]
        for g, ins in enumerate(self.in_lines):
            for ln in ins:
                self.gates_on[ln].append(g)
        for g, ln in enumerate(self.out_line):
            self.gates_on[ln].append(g)
        self.pending: list[int] = []  # lines set but not yet implied
        self.backtracks = 0  # times search() went back to an older choice

    # -- values and undo ---------------------------------------------------

    def assign(self, line: int, value: Logic) -> None:
        """Set a line's value and remember the old one for undo."""
        self.trail.append((line, self.values[line]))
        self.values[line] = value

    def undo_to(self, mark: int) -> None:
        """Undo every assign() made after the trail had length `mark`."""
        while len(self.trail) > mark:
            line, old = self.trail.pop()
            self.values[line] = old
        self.pending.clear()

    def activate(self) -> None:
        """Put the fault effect on the fault site (forced, so not a decision).

        SA0 shows D (good 1 / faulty 0), SA1 shows D-bar. A branch or PO
        tap has no gate of its own, so its good value has to come from the
        stem: set the stem now. A gate-output site is left to the
        J-frontier, and a PI site needs nothing more.
        """
        line = self.circuit.lines[self.fault.line]
        effect = Logic.D if self.fault.stuck_at == 0 else Logic.DBAR
        self.set_value(line.id, effect)
        if line.kind is not LineKind.STEM:
            self.set_value(self.circuit.stem_line[line.net], GOOD[effect])

    # -- implication -------------------------------------------------------

    def set_value(self, line: int, value: Logic) -> bool:
        """Give a line a value and queue it for implication.

        Returns False on a conflict: the line already holds another value.
        X teaches nothing, so it never changes a line.
        """
        old = self.values[line]
        if value == X or old == value:
            return True
        if old != X:
            return False
        self.assign(line, value)
        self.pending.append(line)
        return True

    def imply(self) -> bool:
        """Forward and backward implication until nothing new follows.

        Returns False at the first conflict. What was assigned up to then
        stays on the trail; the caller backtracks, which undoes it.
        """
        while self.pending:
            if not self._imply_line(self.pending.pop()):
                self.pending.clear()
                return False
        return True

    def _imply_line(self, line: int) -> bool:
        """Everything that follows directly from this one line's new value."""
        value = self.values[line]
        stem = self.stem_of[line]
        if line == stem:  # stem -> each branch
            for b in self.branches[line]:
                if not self.set_value(b, self._branch_value(b, value)):
                    return False
        elif not self.set_value(stem, self._stem_value(line, value)):  # branch -> stem
            return False
        return all(self._forward(g) and self._backward(g) for g in self.gates_on[line])

    def _branch_value(self, branch: int, stem_value: Logic) -> Logic:
        """A branch copies its stem, except the faulty side of a fault branch."""
        if branch != self.fault.line:
            return stem_value
        return PAIR_TO_VALUE.get((GOOD[stem_value], Logic(self.fault.stuck_at)), X)

    def _stem_value(self, branch: int, branch_value: Logic) -> Logic:
        """A branch tells the stem its value; a fault branch only its good side."""
        return GOOD[branch_value] if branch == self.fault.line else branch_value

    def _forward(self, gate: int) -> bool:
        """Inputs -> output: the output must equal what the inputs give."""
        return self.set_value(self.out_line[gate], self.implied_output(gate))

    def _backward(self, gate: int) -> bool:
        """Output -> inputs, only where the inputs are forced (one way only).

        A fault on the output line only tells the inputs its good side.
        Real choices (which NAND input gets the 0) are left to justification.
        """
        out = self.values[self.out_line[gate]]
        if self.out_line[gate] == self.fault.line:
            out = GOOD[out]
        if out not in (Logic.ZERO, Logic.ONE) or self.implied_output(gate) != X:
            return True
        gtype = self.circuit.gates[gate].type
        lines, vals = self.in_lines[gate], self.inputs(gate)
        if gtype is GateType.BUFF:
            return self.set_value(lines[0], out)
        if gtype is GateType.NOT:
            return self.set_value(lines[0], Logic(1 - out))
        unknown = [ln for ln, v in zip(lines, vals, strict=True) if v == X]
        if gtype in CONTROLLING:
            c, o = CONTROLLING[gtype]  # any input at c gives output o
            if out != o:  # no input may be controlling
                return all(self.set_value(ln, Logic(1 - c)) for ln in unknown)
            # output o needs one input at c: forced only if it is the last X
            if len(unknown) == 1 and all(v == 1 - c for v in vals if v != X):
                return self.set_value(unknown[0], Logic(c))
            return True
        # XOR / XNOR: the last unknown input is fixed by parity
        known = [v for v in vals if v != X]
        if len(unknown) == 1 and all(v in (Logic.ZERO, Logic.ONE) for v in known):
            parity = sum(known) % 2 ^ (1 if gtype is GateType.XNOR else 0)
            return self.set_value(unknown[0], Logic(out ^ parity))
        return True

    # -- D-drive -----------------------------------------------------------

    def drive_choices(self, gate: int) -> list[Choice]:
        """Ways to push D/D-bar through one D-frontier gate.

        AND/NAND/OR/NOR: every X side input gets the non-controlling value,
        so the gate's output is decided by the fault effect alone.
        XOR/XNOR: any 0/1 side values let D through; try every combination
        (mixed values matter on gates with 3 or more inputs).
        """
        gtype = self.circuit.gates[gate].type
        side = [
            ln
            for ln, v in zip(self.in_lines[gate], self.inputs(gate), strict=True)
            if v == X
        ]
        if gtype in CONTROLLING:
            c, _ = CONTROLLING[gtype]
            return [[(ln, Logic(1 - c)) for ln in side]]
        if gtype in (GateType.XOR, GateType.XNOR):
            # every 0/1 combination of the X side inputs (2^k choices)
            combos = itertools.product((Logic.ZERO, Logic.ONE), repeat=len(side))
            return [list(zip(side, combo, strict=True)) for combo in combos]
        return [[]]  # NOT/BUFF: nothing to choose, implication drives it

    def apply(self, choice: Choice) -> bool:
        """Make every assignment of one choice, then imply. False = conflict."""
        return all(self.set_value(ln, v) for ln, v in choice) and self.imply()

    def d_drive(self) -> bool:
        """One D-drive step: pick a D-frontier gate and push the effect through.

        Every way of driving every frontier gate goes into one decision
        (gates nearest the outputs first), so backtracking can later try
        another gate. Returns False if the D-frontier is empty (the fault
        effect can no longer reach a PO) or the first choice conflicts.
        """
        frontier = self.d_frontier()
        if not frontier:
            return False
        level = self.circuit.nets
        frontier.sort(key=lambda g: -level[self.circuit.gates[g].output].level)
        choices = [ch for g in frontier for ch in self.drive_choices(g)]
        return self.apply(self.decide("drive", frontier[0], choices))

    def propagate(self) -> bool:
        """D-drive until D/D-bar is at a PO. False at the first failure."""
        while not self.fault_at_po():
            if not self.d_drive():
                return False
        return True

    # -- justification -----------------------------------------------------

    def justify_choices(self, gate: int) -> list[Choice]:
        """Ways to make a J-frontier gate's inputs give its output value.

        AND/NAND/OR/NOR with the controlled output (e.g. NAND = 1): one
        choice per X input, that input at the controlling value. (The
        non-controlled output is already forced by backward implication.)
        XOR/XNOR: the first X input at 0, then at 1; implication fills in
        the last one by parity. A fault on the output asks for its good side.
        """
        gtype = self.circuit.gates[gate].type
        unknown = [
            ln
            for ln, v in zip(self.in_lines[gate], self.inputs(gate), strict=True)
            if v == X
        ]
        if not unknown:
            return []
        if gtype in CONTROLLING:
            c, o = CONTROLLING[gtype]
            out = self.output(gate)
            if self.out_line[gate] == self.fault.line:
                out = GOOD[out]
            if out == o:
                return [[(ln, Logic(c))] for ln in unknown]
            return [[(ln, Logic(1 - c)) for ln in unknown]]
        return [[(unknown[0], Logic.ZERO)], [(unknown[0], Logic.ONE)]]

    def justify(self) -> bool:
        """One justification step on the deepest J-frontier gate.

        Deepest first (highest level), so each choice moves the unjustified
        values one gate nearer the PIs. Returns False if that gate has no
        way left or the first choice conflicts.
        """
        frontier = self.j_frontier()
        gate = max(
            frontier,
            key=lambda g: self.circuit.nets[self.circuit.gates[g].output].level,
        )
        choices = self.justify_choices(gate)
        if not choices:
            return False
        return self.apply(self.decide("justify", gate, choices))

    def justify_all(self) -> bool:
        """Justify until the J-frontier is empty: every value comes from the PIs."""
        while self.j_frontier():
            if not self.justify():
                return False
        return True

    def test_cube(self) -> Vector:
        """PI values of the good circuit, X where the search left a PI free."""
        chars = {Logic.ZERO: "0", Logic.ONE: "1", X: "X"}
        return Vector(
            "".join(
                chars[GOOD[self.values[self.circuit.stem_line[pi]]]]
                for pi in self.circuit.pis
            )
        )

    # -- search ------------------------------------------------------------

    def search(self, backtrack_limit: int, deadline: float = math.inf) -> FaultStatus:
        """The whole D-algorithm for this one fault.

        Loop: D-drive until D/D-bar is at a PO, then justify until the
        J-frontier is empty. On any conflict, backtrack to the newest
        decision that still has an untried choice and go on from there.

        DETECTED: test_cube() now holds a test.
        UNDETECTABLE: every choice was tried and failed (fault redundant).
        ABORTED: more than backtrack_limit backtracks were needed, or the
        CPU clock (time.process_time) passed `deadline`.
        """
        self.backtracks = 0
        self.activate()
        ok = self.imply()
        while True:
            if time.process_time() > deadline:
                return FaultStatus.ABORTED  # checked every step: one step can be slow
            if ok:
                if not self.fault_at_po():
                    ok = self.d_drive()
                elif self.j_frontier():
                    ok = self.justify()
                else:
                    return FaultStatus.DETECTED
                continue
            if self.backtracks >= backtrack_limit:
                return FaultStatus.ABORTED
            choice = self.backtrack()
            if choice is None:
                return FaultStatus.UNDETECTABLE
            self.backtracks += 1
            ok = self.apply(choice)

    # -- decisions ---------------------------------------------------------

    def decide(self, kind: str, gate: int, choices: list[Choice]) -> Choice:
        """Push a decision and return its first choice to try.

        `choices` are all the alternatives, best first; the rest stay on
        the stack for backtracking.
        """
        decision = Decision(kind, gate, choices, len(self.trail))
        self.stack.append(decision)
        return decision.choices.pop(0)

    def backtrack(self) -> Choice | None:
        """Undo the newest decision and return its next choice.

        Decisions with no choices left are popped (their own undo is done
        too) and the one below is tried. None means the stack is empty:
        the search space is exhausted.
        """
        while self.stack:
            decision = self.stack[-1]
            self.undo_to(decision.trail_mark)
            if decision.choices:
                return decision.choices.pop(0)
            self.stack.pop()
        return None

    # -- gate views --------------------------------------------------------

    def inputs(self, gate: int) -> list[Logic]:
        return [self.values[line] for line in self.in_lines[gate]]

    def output(self, gate: int) -> Logic:
        return self.values[self.out_line[gate]]

    def implied_output(self, gate: int) -> Logic:
        """What the gate's inputs alone give at its output line.

        If the fault sits on this output, the faulty side is the stuck
        value whatever the inputs are, so only the good side comes from
        the gate.
        """
        value = eval_gate5(self.circuit.gates[gate].type, self.inputs(gate))
        if self.out_line[gate] == self.fault.line:
            good = GOOD[value]
            stuck = Logic(self.fault.stuck_at)
            return PAIR_TO_VALUE.get((good, stuck), X)
        return value

    # -- frontiers ---------------------------------------------------------

    def d_frontier(self) -> list[int]:
        """Gates whose output is still X and that have D or D̄ on an input.

        These are the places the fault effect can be pushed forward.
        An empty D-frontier with no D at a PO means this branch failed.
        """
        return [
            g.id
            for g in self.circuit.gates
            if self.output(g.id) == X
            and any(v in FAULT_EFFECT for v in self.inputs(g.id))
        ]

    def j_frontier(self) -> list[int]:
        """Gates whose output has a value that the inputs do not give yet.

        Each one still needs input values chosen to justify its output.
        """
        return [
            g.id
            for g in self.circuit.gates
            if self.output(g.id) != X and self.implied_output(g.id) == X
        ]

    def fault_at_po(self) -> bool:
        """True once D or D̄ has reached a primary output."""
        return any(self.values[line] in FAULT_EFFECT for line in self.po_lines)


# A choice is a list of (line, value) assignments made together, e.g. the
# side inputs of one D-frontier gate set to the non-controlling value.
Choice = list[tuple[int, Logic]]


@dataclass(slots=True)
class Decision:
    """One entry on the decision stack."""

    kind: str  # "drive" (D-frontier) or "justify" (J-frontier)
    gate: int
    choices: list[Choice] = field(default_factory=list)  # not yet tried
    trail_mark: int = 0  # trail length before this decision


def _po_line(circuit: Circuit, net: int) -> int:
    """The line a PO observes: its PO branch if the net fans out, else the stem."""
    stem = circuit.stem_line[net]
    for line in circuit.lines[stem + 1 :]:
        if line.net != net:
            break
        if line.kind is LineKind.PO_BRANCH:
            return line.id
    return stem
