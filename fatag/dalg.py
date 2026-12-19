"""D-algorithm search state (spec §2): line values, decision stack, frontiers.

This module holds only the data structures. The search itself (activation,
D-drive, implication, justification, backtracking) comes in Step 3.

Values live on lines, not nets, because a fault can sit on a fanout branch:
then the stem is 1 while that one branch carries D.

Undo works with a trail. Every assign() records (line, old value) on the
trail. A decision remembers how long the trail was when it was made, so
backtracking pops the trail back to that length and the state is exactly
what it was before the decision. Nothing is ever copied.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from fatag.faults import gate_input_lines
from fatag.logic5 import GOOD, PAIR_TO_VALUE, eval_gate5
from fatag.model import Circuit, Fault, LineKind, Logic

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

    def activate(self) -> None:
        """Put the fault effect on the fault site (forced, so not a decision).

        SA0 shows D (good 1 / faulty 0), SA1 shows D-bar. A branch or PO
        tap has no gate of its own, so its good value has to come from the
        stem: set the stem now. A gate-output site is left to the
        J-frontier, and a PI site needs nothing more.
        """
        line = self.circuit.lines[self.fault.line]
        effect = Logic.D if self.fault.stuck_at == 0 else Logic.DBAR
        self.assign(line.id, effect)
        if line.kind is not LineKind.STEM:
            self.assign(self.circuit.stem_line[line.net], GOOD[effect])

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
