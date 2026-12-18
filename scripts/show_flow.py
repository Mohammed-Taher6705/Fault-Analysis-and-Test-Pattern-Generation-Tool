"""Walk through every FaTA-G stage finished so far, on one netlist.

Run from the repo root:
    python scripts/show_flow.py                         (c17)
    python scripts/show_flow.py benchmarks/c432.bench   (any .bench file)

Big circuits print only the first few rows of each list.
"""

from __future__ import annotations

import random
import sys
import time
from pathlib import Path

from fatag.faults import build_fault_list, collapse, fault_label
from fatag.faultsim import fanout_cone, fault_simulate
from fatag.logic5 import format_table
from fatag.model import GateType, LineKind, Vector
from fatag.parser import read_bench
from fatag.sim2 import simulate
from fatag.sim3 import simulate3

SHOW = 8  # rows printed per list


def header(n: int, title: str) -> None:
    print(f"\n{'=' * 64}\nSTAGE {n}: {title}\n{'=' * 64}")


def more(total: int) -> None:
    if total > SHOW:
        print(f"   ... {total - SHOW} more")


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("benchmarks/c17.bench")
    rng = random.Random(1)

    header(1, "Parse the netlist (parser.py)")
    c = read_bench(path)
    names = [c.nets[n].name for n in c.pis]
    print(f"   File               : {path}")
    print(f"   PIs ({len(c.pis):>3})          : {' '.join(names[:SHOW])}")
    print(
        f"   POs ({len(c.pos):>3})          : "
        f"{' '.join(c.nets[n].name for n in c.pos[:SHOW])}"
    )
    for gate in c.gates[:SHOW]:
        ins = ", ".join(c.nets[i].name for i in gate.inputs)
        print(
            f"   gate {gate.id:<4} {c.nets[gate.output].name} = "
            f"{gate.type.value}({ins})"
        )
    more(len(c.gates))

    header(2, "Circuit statistics (model.py)")
    types = " ".join(f"{t.value}:{n}" for t, n in c.gate_type_counts().items())
    print(f"   Gates              : {len(c.gates)}")
    print(f"   Gate types         : {types}")
    print(f"   Nets               : {len(c.nets)}  (= PIs + gates)")
    print(f"   Levels (max depth) : {c.depth}")

    header(3, "Lines: stems and fan-out branches (parser.build_lines)")
    branches = sum(1 for ln in c.lines if ln.kind is not LineKind.STEM)
    print(f"   Lines = nets + branches = {len(c.nets)} + {branches} = {len(c.lines)}")
    for line in [ln for ln in c.lines if ln.kind is not LineKind.STEM][:SHOW]:
        print(f"   line {line.id:<4} {line.kind.value:<9} {line.label(c)}")
    more(branches)

    header(4, "Levelization (parser.levelize)")
    by_level: dict[int, list[str]] = {}
    for net in c.nets:
        by_level.setdefault(net.level, []).append(net.name)
    for level in sorted(by_level)[:SHOW]:
        nets = by_level[level]
        tail = " ..." if len(nets) > SHOW else ""
        print(f"   L{level:<3} {' '.join(nets[:SHOW])}{tail}")
    more(len(by_level))

    header(5, "Two-valued bit-parallel simulation (sim2.py)")
    vecs = [Vector("".join(rng.choice("01") for _ in c.pis)) for _ in range(4)]
    for v, out in zip(vecs, simulate(c, vecs), strict=True):
        print(f"   in {v.bits[:40]:<40} -> out {out[:20]}")

    header(6, "Three-valued 0/1/X simulation (sim3.py)")
    xvecs = [Vector("X" * len(c.pis)), Vector("0" + "X" * (len(c.pis) - 1))]
    for v, out in zip(xvecs, simulate3(c, xvecs), strict=True):
        print(f"   in {v.bits[:40]:<40} -> out {out[:20]}")

    header(7, "Five-valued D-calculus, NAND table (logic5.py)")
    for row in format_table(GateType.NAND).splitlines():
        print(f"   {row}")

    header(8, "Fault list and equivalence collapsing (faults.py)")
    full = build_fault_list(c)
    col = collapse(c, full)
    print(
        f"   Uncollapsed : {len(full.faults)} (SA0 {full.count(0)}, "
        f"SA1 {full.count(1)})  = 2 x {len(c.lines)} lines"
    )
    print(
        f"   Collapsed   : {len(col.faults)} (SA0 {col.count(0)}, SA1 {col.count(1)})"
    )
    merged = [(r, m) for r, m in col.classes.items() if len(m) > 1]
    for rep, members in merged[:SHOW]:
        others = ", ".join(fault_label(full.faults[f], c) for f in members if f != rep)
        print(f"   keep {fault_label(full.faults[rep], c):<22} drops {others}")
    more(len(merged))

    header(9, "Fault simulation on the fan-out cone (faultsim.py)")
    fault = next(f for f in col.faults if c.lines[f.line].kind is LineKind.BRANCH)
    line = c.lines[fault.line]
    cone = fanout_cone(c, [line.sink[0]])
    cone_names = [c.nets[c.gates[g].output].name for g in cone]
    print(
        f"   Example fault {fault_label(fault, c)}: re-simulates "
        f"{len(cone)} of {len(c.gates)} gates"
    )
    print(
        f"   Cone: {' '.join(cone_names[: SHOW * 2])}"
        f"{' ...' if len(cone) > SHOW * 2 else ''}"
    )

    if len(c.pis) <= 12:  # small: try every input combination
        n = len(c.pis)
        sim_vecs = [Vector(format(i, f"0{n}b")) for i in range(2**n)]
        what = f"all {len(sim_vecs)} input combinations"
    else:
        sim_vecs = [
            Vector("".join(rng.choice("01") for _ in c.pis)) for _ in range(1000)
        ]
        what = "1000 random vectors (seed 1)"
    t0 = time.process_time()
    full = fault_simulate(c, col, sim_vecs, drop=False)
    cpu_full = time.process_time() - t0
    t0 = time.process_time()
    dropped = fault_simulate(c, col, sim_vecs, drop=True)
    cpu_drop = time.process_time() - t0
    found = sum(1 for d in full.values() if d)
    print(f"   Vectors     : {what}")
    print(f"   {'fault':<22} {'--no-drop':>12}   with dropping")
    for f in col.faults[:SHOW]:
        hits = full[f.id]
        first = sim_vecs[dropped[f.id][0]].bits[:20] if dropped[f.id] else "-"
        print(f"   {fault_label(f, c):<22} {len(hits):>4} vectors   first {first}")
    more(len(col.faults))
    print(
        f"   Detected    : {found} of {len(col.faults)} "
        f"({100 * found / len(col.faults):.2f}%), same with and without dropping"
    )
    print(
        f"   CPU time    : {cpu_drop:.2f} s with dropping, {cpu_full:.2f} s --no-drop"
    )

    print("\nNot built yet: --mode faultsim and --fill, D-algorithm, coverage, report.")


if __name__ == "__main__":
    main()
