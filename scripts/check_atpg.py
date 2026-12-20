"""Run ATPG on a netlist and double-check every verdict independently.

Run from the repo root:
    python scripts/check_atpg.py                          (c17)
    python scripts/check_atpg.py benchmarks/c432.bench
    python scripts/check_atpg.py my_small.bench --time-limit 10
    python scripts/check_atpg.py examples/xor3_bug.bench --no-random

--no-random skips the random phase, so the D-algorithm has to decide every
fault itself; that is the harshest test of its redundancy proofs.

1. Runs the same ATPG as fata-g (random phase + D-algorithm + compaction).
2. Re-simulates every fault against the final vectors with fatag.verify,
   which does not use the fast fault simulator: every DETECTED fault must
   be caught, no UNDETECTABLE fault may be caught, and the detection table
   must name vectors that really detect their fault.
3. If the circuit has at most 20 inputs, tries all 2^n input vectors for
   every fault to confirm each UNDETECTABLE (redundancy) proof.
"""

from __future__ import annotations

import argparse
import time
from pathlib import Path

from fatag.atpg import RANDOM_PATTERNS, run_atpg
from fatag.faults import fault_label
from fatag.model import Config, FaultStatus
from fatag.parser import read_bench
from fatag.verify import MAX_EXHAUSTIVE_PIS, check_redundancy, check_result


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("netlist", nargs="?", default="benchmarks/c17.bench")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--time-limit", type=float, default=60.0)
    p.add_argument("--collapse", choices=["equiv", "none"], default="equiv")
    p.add_argument("--no-random", action="store_true", help="skip the random phase")
    args = p.parse_args()

    circuit = read_bench(Path(args.netlist))
    config = Config(
        netlist=Path(args.netlist),
        seed=args.seed,
        time_limit=args.time_limit,
        collapse=args.collapse,
    )
    print(
        f"{Path(args.netlist).name}: {len(circuit.pis)} PIs, {len(circuit.gates)} gates"
    )

    result = run_atpg(config, circuit, [], 0 if args.no_random else RANDOM_PATTERNS)
    counts = {s: result.count(s) for s in FaultStatus}
    print("\n1. ATPG")
    print(f"   Faults            : {len(result.status)}")
    print(f"   Detected          : {counts[FaultStatus.DETECTED]}")
    print(f"   Undetectable      : {counts[FaultStatus.UNDETECTABLE]}")
    print(f"   Aborted           : {counts[FaultStatus.ABORTED]}")
    print(f"   Vectors           : {len(result.vectors)}")
    print(f"   CPU time          : {result.cpu_time:.2f} s")

    print("\n2. Every vector and verdict re-simulated independently")
    t0 = time.process_time()
    problems = check_result(result)
    print(f"   Result            : {'OK' if not problems else 'PROBLEMS'}")
    print(f"   CPU time          : {time.process_time() - t0:.2f} s")

    print("\n3. Redundancy proofs checked by trying every input vector")
    if len(circuit.pis) > MAX_EXHAUSTIVE_PIS:
        print(
            f"   Skipped: {len(circuit.pis)} PIs means 2^{len(circuit.pis)} "
            f"vectors (limit {MAX_EXHAUSTIVE_PIS} PIs)"
        )
    else:
        t0 = time.process_time()
        found = check_redundancy(result)
        problems += found
        proofs = counts[FaultStatus.UNDETECTABLE]
        print(f"   Vectors per fault : {2 ** len(circuit.pis)}")
        print(f"   Proofs checked    : {proofs} undetectable, all detected faults")
        print(f"   Result            : {'OK' if not found else 'PROBLEMS'}")
        print(f"   CPU time          : {time.process_time() - t0:.2f} s")
        wrong = {int(line.split()[1]) for line in found}  # "fault <id> is ..."
        for fault in result.evaluated.faults:
            if result.status[fault.id] is FaultStatus.UNDETECTABLE:
                verdict = "WRONG, it has a test" if fault.id in wrong else "confirmed"
                print(f"   undetectable: {fault_label(fault, circuit):<16} {verdict}")

    if problems:
        print(f"\n{len(problems)} problem(s):")
        for line in problems[:20]:
            print(f"   {line}")
        return 1
    print("\nAll checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
