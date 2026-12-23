"""What the window shows, worked out without any window code.

- coverage_curve: how many faults are detected after each test vector.
- fault_effect: how one fault changes the circuit under one vector.
- layout: where to draw each gate and wire of a small circuit.
"""

from __future__ import annotations

from dataclasses import dataclass

from fatag.model import Circuit, Fault, LineKind, Result, Vector
from fatag.sim2 import eval_gate, pack, simulate_words


def coverage_curve(result: Result) -> list[int]:
    """curve[k] = faults detected by the first k vectors; curve[0] is 0."""
    new = [0] * (len(result.vectors) + 1)
    for found in result.detected_by.values():
        new[found[0] + 1] += 1  # found[0]: first detecting vector, from 0
    curve = []
    total = 0
    for n in new:
        total += n
        curve.append(total)
    return curve


@dataclass(slots=True)
class FaultEffect:
    good: list[int]  # value of each net without the fault
    faulty: list[int]  # value of each net with the fault
    seen: dict[tuple[int, int], int]  # (gate, pin) -> value it reads with the fault
    path: list[int]  # nets the effect goes through, fault site to output

    def pin_differs(self, circuit: Circuit, gate: int, pin: int) -> bool:
        net = circuit.gates[gate].inputs[pin]
        return self.seen[(gate, pin)] != self.good[net]


def fault_effect(circuit: Circuit, fault: Fault, vector: Vector) -> FaultEffect:
    """Simulate one vector with and without the fault."""
    line = circuit.lines[fault.line]
    good = simulate_words(circuit, pack([vector], len(circuit.pis)), 1)
    faulty = list(good)
    if line.kind is LineKind.STEM:
        faulty[line.net] = fault.stuck_at
    seen = {}
    for gate in (circuit.gates[g] for g in circuit.topo_order):
        for pin, net in enumerate(gate.inputs):
            here = line.kind is LineKind.BRANCH and line.sink == (gate.id, pin)
            seen[(gate.id, pin)] = fault.stuck_at if here else faulty[net]
        if line.kind is LineKind.STEM and gate.output == line.net:
            continue  # stuck, whatever its gate says
        inputs = [seen[(gate.id, pin)] for pin in range(len(gate.inputs))]
        faulty[gate.output] = eval_gate(gate.type, inputs, 1)
    effect = FaultEffect(good, faulty, seen, [])
    effect.path = _path(circuit, fault, effect)
    return effect


def _path(circuit: Circuit, fault: Fault, effect: FaultEffect) -> list[int]:
    """One way the effect reaches an output; [] if this vector shows nothing."""
    line = circuit.lines[fault.line]
    if line.kind is LineKind.PO_BRANCH:
        return [line.net] if effect.good[line.net] != fault.stuck_at else []
    reached = [po for po in circuit.pos if effect.good[po] != effect.faulty[po]]
    if not reached:
        return []
    net = min(reached, key=lambda n: circuit.nets[n].level)
    path = [net]
    # Walk back from the output to the fault, always through a changed input.
    while not (line.kind is LineKind.STEM and net == line.net):
        gate = circuit.gates[circuit.nets[net].driver]
        pin = next(
            p
            for p in range(len(gate.inputs))
            if effect.pin_differs(circuit, gate.id, p)
        )
        net = gate.inputs[pin]
        path.append(net)
        if line.kind is LineKind.BRANCH and line.sink == (gate.id, pin):
            break
    return path[::-1]


# A drawing node: ("net", net id) is a PI or a gate, ("po", net id) an output
# label, ("bend", net id, column) a point where a long wire passes a column.
Node = tuple


@dataclass(slots=True)
class Layout:
    place: dict[Node, tuple[int, float]]  # node -> (column, row)
    columns: int
    rows: int

    def wire(self, circuit: Circuit, net: int, target: Node) -> list[Node]:
        """The nodes a wire goes through, from its net to the target node."""
        first = circuit.nets[net].level + 1
        last = self.place[target][0]
        bends = [("bend", net, column) for column in range(first, last)]
        return [("net", net), *bends, target]


def layout(circuit: Circuit) -> Layout:
    """Column = level, so signals go left to right. Rows are sorted a few
    times by the average row of the neighbours, which removes most crossings."""
    last = circuit.depth + 1  # the output labels
    columns: list[list[Node]] = [[] for _ in range(last + 1)]
    links: dict[Node, list[Node]] = {}

    def add(node: Node, column: int) -> None:
        if node not in links:
            links[node] = []
            columns[column].append(node)

    for net in circuit.nets:
        add(("net", net.id), net.level)
    for po in circuit.pos:
        add(("po", po), last)
    for net in circuit.nets:
        gates = [circuit.gates[g] for g, _pin in net.sinks]
        ends = [(("net", g.output), circuit.nets[g.output].level) for g in gates]
        if net.is_po:
            ends.append((("po", net.id), last))
        for target, column in ends:
            before: Node = ("net", net.id)
            for c in range(net.level + 1, column):
                bend = ("bend", net.id, c)
                add(bend, c)
                links[before].append(bend)
                links[bend].append(before)
                before = bend
            links[before].append(target)
            links[target].append(before)

    rows = max(len(column) for column in columns)
    place: dict[Node, tuple[int, float]] = {}

    def spread(c: int) -> None:
        gap = rows / len(columns[c])
        for i, node in enumerate(columns[c]):
            place[node] = (c, (i + 0.5) * gap - 0.5)

    for c in range(len(columns)):
        spread(c)
    for sweep in range(8):
        forward = sweep % 2 == 0
        for c in range(len(columns)) if forward else reversed(range(len(columns))):

            def average(node: Node, c: int = c, forward: bool = forward) -> float:
                side = [
                    place[n][1] for n in links[node] if (place[n][0] < c) is forward
                ]
                return sum(side) / len(side) if side else place[node][1]

            columns[c].sort(key=average)
            spread(c)
    return Layout(place, len(columns), rows)
