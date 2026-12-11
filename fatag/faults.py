"""Fault list (spec §4.2): SA0 and SA1 on every line.

Uncollapsed faults = 2 x lines. Fault ids follow line order, SA0 before
SA1, so fault 2*i is line i stuck-at-0 and fault 2*i + 1 is line i
stuck-at-1. Collapsing (§4.3) is added on top of this list later.
"""

from __future__ import annotations

from fatag.model import Circuit, Fault, FaultList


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
