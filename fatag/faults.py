"""Fault list (spec §4.2): SA0 and SA1 on every line.

Uncollapsed faults = 2 x lines. Fault ids follow line order, SA0 before
SA1, so fault 2*i is line i stuck-at-0 and fault 2*i + 1 is line i
stuck-at-1. Collapsing (§4.3) is added on top of this list later.
"""

from __future__ import annotations

from fatag.model import Circuit, Fault, FaultList, GateType, LineKind


def build_fault_list(circuit: Circuit) -> FaultList:
    """Uncollapsed list: every line gets SA0 and SA1, in line order.

    Needs circuit.lines, which the parser's build_lines fills in.
    """
    faults = []
    for line in circuit.lines:
        for stuck_at in (0, 1):
            faults.append(Fault(id=len(faults), line=line.id, stuck_at=stuck_at))
    return FaultList(faults=faults, collapsed=False)


def fault_label(fault: Fault, circuit: Circuit) -> str:
    """Report form, e.g. 'G3gat->G11gat SA1'."""
    return f"{circuit.lines[fault.line].label(circuit)} SA{fault.stuck_at}"




# ---------------------------------------------------------------------------
# Equivalence collapsing (§4.3)
# ---------------------------------------------------------------------------

# AND/NAND/OR/NOR: (c, o) means every input SA-c is equivalent to output SA-o.
# c is the gate's controlling value. XOR/XNOR have no equivalences.
CONTROLLING = {
    GateType.AND: (0, 0),
    GateType.NAND: (0, 1),
    GateType.OR: (1, 1),
    GateType.NOR: (1, 0),
}


def fault_id(line: int, stuck_at: int) -> int:
    """Id of a fault in the uncollapsed list (see build_fault_list)."""
    return 2 * line + stuck_at


def gate_input_lines(circuit: Circuit) -> dict[tuple[int, int], int]:
    """(gate id, pin) -> the line that pin sees: its branch, or the stem."""
    seen = {}
    for line in circuit.lines:
        if line.kind is LineKind.BRANCH:
            seen[line.sink] = line.id
    for gate in circuit.gates:
        for pin, net in enumerate(gate.inputs):
            seen.setdefault((gate.id, pin), circuit.stem_line[net])
    return seen


def equivalence_groups(circuit: Circuit) -> list[list[int]]:
    """Groups of uncollapsed fault ids that §4.3 says are equivalent.

    The first fault of each group is on the gate's first input.
    """
    pin_line = gate_input_lines(circuit)
    groups = []
    for gate_id in circuit.topo_order:
        gate = circuit.gates[gate_id]
        out = circuit.stem_line[gate.output]
        ins = [pin_line[(gate_id, pin)] for pin in range(len(gate.inputs))]
        if gate.type in CONTROLLING:
            c, o = CONTROLLING[gate.type]
            groups.append([fault_id(i, c) for i in ins] + [fault_id(out, o)])
        elif gate.type is GateType.BUFF:
            groups += [[fault_id(ins[0], v), fault_id(out, v)] for v in (0, 1)]
        elif gate.type is GateType.NOT:
            groups += [[fault_id(ins[0], v), fault_id(out, 1 - v)] for v in (0, 1)]
    return groups


def collapse(circuit: Circuit, full: FaultList) -> FaultList:
    """Equivalence-collapsed list: one representative per class.

    Union-find: parent[f] points towards the representative of f's class.
    Gates are visited input-to-output (topo order) and each group joins the
    class of its first input, so the representative is always the fault
    nearest the inputs, first input on ties (§4.3).
    """
    parent = list(range(len(full.faults)))

    def find(f: int) -> int:
        while parent[f] != f:
            parent[f] = parent[parent[f]]  # shortcut the path as we go
            f = parent[f]
        return f

    for group in equivalence_groups(circuit):
        root = find(group[0])
        for f in group[1:]:
            parent[find(f)] = root

    classes: dict[int, list[int]] = {}
    for f in range(len(full.faults)):
        classes.setdefault(find(f), []).append(f)
    reps = sorted(classes)
    return FaultList(
        faults=[full.faults[r] for r in reps],
        collapsed=True,
        classes={r: classes[r] for r in reps},
    )


def evaluated_fault_list(circuit: Circuit, mode: str) -> FaultList:
    """The list ATPG and fault simulation work on: --collapse equiv | none."""
    full = build_fault_list(circuit)
    if mode == "none":
        return full
    if mode == "equiv":
        return collapse(circuit, full)
    raise ValueError(f"unknown collapse mode {mode!r}")
