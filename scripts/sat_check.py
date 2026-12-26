"""Check with a SAT solver that no detectable fault was missed (report section 8).

For every fault that the final vectors of a run do not detect, build one
formula that is satisfiable only if some input vector makes the good and the
faulty circuit differ at an output (Larrabee, 1992). "Unsatisfiable" means
that the fault is redundant on this netlist. As a control, up to 200 detected
faults per circuit are checked too: those must be satisfiable.

The solver is CaDiCaL 1.5.3, called through the Python package python-sat.
The check uses the parser, the fault list and the fault simulator of FaTA-G,
so it cannot find a mistake in those. It does not use the D-algorithm.

    pip install -e ".[sat]"
    python scripts/sat_check.py                 (every circuit in results/)
    python scripts/sat_check.py c432 c1908

It reads the final vectors from results/<circuit>.json. c6288 takes about
8 minutes; all the others together take under a minute.
"""

from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path

from pysat.solvers import Cadical153

from fatag.faults import evaluated_fault_list
from fatag.faultsim import fault_simulate
from fatag.model import Circuit, Fault, GateType, LineKind, Vector
from fatag.parser import read_bench

ALL = "c17 c432 c499 c880 c1355 c1908 c2670 c3540 c5315 c7552 c6288".split()
CONTROL = 200  # detected faults checked per circuit


class Formula:
    """Clauses in CNF; a variable is a positive int, its inverse the negative."""

    def __init__(self) -> None:
        self.count = 0  # variables used so far
        self.clauses: list[list[int]] = []

    def new(self) -> int:
        self.count += 1
        return self.count

    def gate(self, kind: GateType, inputs: list[int]) -> int:
        """Return a variable equal to the gate's output."""
        if kind in (GateType.BUFF, GateType.NOT):
            return inputs[0] if kind is GateType.BUFF else -inputs[0]
        if kind in (GateType.XOR, GateType.XNOR):
            out = inputs[0]
            for b in inputs[1:]:
                a, out = out, self.new()
                self.clauses += [
                    [-out, a, b],
                    [-out, -a, -b],
                    [out, -a, b],
                    [out, a, -b],
                ]
            return -out if kind is GateType.XNOR else out
        if kind in (GateType.OR, GateType.NOR):  # OR(a, b) = NOT AND(-a, -b)
            conj = self.gate(GateType.AND, [-i for i in inputs])
            return conj if kind is GateType.NOR else -conj
        out = self.new()
        self.clauses += [[-out, i] for i in inputs]
        self.clauses.append([out, *(-i for i in inputs)])
        return -out if kind is GateType.NAND else out


def testable(circuit: Circuit, fault: Fault) -> bool:
    """True if some input vector detects the fault, False if none does."""
    f = Formula()
    line = circuit.lines[fault.line]
    true = f.new()
    f.clauses.append([true])
    stuck = true if fault.stuck_at else -true
    good = [0] * len(circuit.nets)
    for net in circuit.pis:
        good[net] = f.new()
    for g in circuit.topo_order:
        gate = circuit.gates[g]
        good[gate.output] = f.gate(gate.type, [good[n] for n in gate.inputs])
    bad = list(good)
    if line.kind is LineKind.STEM:
        bad[line.net] = stuck
    for g in circuit.topo_order:
        gate = circuit.gates[g]
        if line.kind is LineKind.STEM and gate.output == line.net:
            continue
        seen = [
            stuck if line.kind is LineKind.BRANCH and line.sink == (g, pin) else bad[n]
            for pin, n in enumerate(gate.inputs)
        ]
        if seen != [good[n] for n in gate.inputs]:
            bad[gate.output] = f.gate(gate.type, seen)
    differ = []
    for po in circuit.pos:
        tap = line.kind is LineKind.PO_BRANCH and line.net == po
        value = stuck if tap else bad[po]
        if value != good[po]:
            differ.append(f.gate(GateType.XOR, [good[po], value]))
    if not differ:
        return False
    f.clauses += [differ, [-good[line.net] if fault.stuck_at else good[line.net]]]
    with Cadical153(bootstrap_with=f.clauses) as solver:
        return solver.solve()


def check(name: str) -> bool:
    """Check one circuit, print one line, return True if everything holds."""
    circuit = read_bench(Path(f"benchmarks/{name}.bench"))
    report = json.loads(Path(f"results/{name}.json").read_text(encoding="utf-8"))
    vectors = [Vector(v["bits"]) for v in report["vectors"]]
    faults = evaluated_fault_list(circuit, "equiv")
    hits = fault_simulate(circuit, faults, vectors)
    missed = [f for f in faults.faults if not hits[f.id]]
    found = [f for f in faults.faults if hits[f.id]]
    start = time.process_time()
    redundant = sum(not testable(circuit, f) for f in missed)
    sample = random.Random(1).sample(found, min(CONTROL, len(found)))
    control = sum(testable(circuit, f) for f in sample)
    print(
        f"{name:>6}: {len(missed)} not detected, {redundant} of them redundant; "
        f"control: {control} of {len(sample)} detected faults testable; "
        f"{time.process_time() - start:.1f} s",
        flush=True,
    )
    return redundant == len(missed) and control == len(sample)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("circuits", nargs="*", default=ALL)
    args = p.parse_args()
    return 0 if all([check(name) for name in args.circuits]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
