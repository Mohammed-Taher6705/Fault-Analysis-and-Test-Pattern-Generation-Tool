"""Demo: the random-pattern phase, block by block, then full ATPG with it.

Run from the repo root:
    python scripts/demo_random_phase.py                       (c432)
    python scripts/demo_random_phase.py benchmarks/c1908.bench
    python scripts/demo_random_phase.py benchmarks/c880.bench --seed 7
"""

from __future__ import annotations

import argparse
import random
import time
from pathlib import Path

from fatag.atpg import RANDOM_PATTERNS, run_atpg
from fatag.faults import evaluated_fault_list
from fatag.model import Config, FaultStatus
from fatag.parser import read_bench
from fatag.random_phase import MIN_GAIN, random_phase


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("netlist", nargs="?", default="benchmarks/c432.bench")
    p.add_argument("--seed", type=int, default=1)
    args = p.parse_args()

    circuit = read_bench(Path(args.netlist))
    faults = evaluated_fault_list(circuit, "equiv")
    total = len(faults.faults)
    print(f"{Path(args.netlist).name}: {len(circuit.pis)} PIs, {total} faults")

    print(f"\nPART 1: random phase alone (blocks of 64, stop below {MIN_GAIN:.0%})")
    t0 = time.process_time()
    r = random_phase(circuit, faults, random.Random(args.seed))
    cpu = time.process_time() - t0
    print(
        f"   {'block':>5} {'tried':>6} {'new':>5} {'gain':>7} {'detected':>9} {'FC':>8}"
    )
    for i, b in enumerate(r.blocks, start=1):
        note = "  <- below 1%, stop" if b.gain < MIN_GAIN else ""
        print(
            f"   {i:>5} {b.vectors_tried:>6} {b.new_detected:>5} {b.gain:>7.2%} "
            f"{b.total_detected:>9} {b.total_detected / total:>8.2%}{note}"
        )
    print(f"   Stop reason       : {r.stop_reason}")
    print(f"   Vectors tried     : {r.tried}")
    print(
        f"   Vectors kept      : {len(r.vectors)} (only those that found a new fault)"
    )
    print(f"   Faults detected   : {len(r.detected)} of {total}")
    print(f"   Left for D-alg    : {total - len(r.detected)}")
    print(f"   CPU time          : {cpu:.2f} s")

    print("\nPART 2: full ATPG, without and with the random phase")
    config = Config(netlist=Path(args.netlist), seed=args.seed)
    for label, patterns in (("no random phase", 0), ("random phase", RANDOM_PATTERNS)):
        res = run_atpg(config, circuit, [], random_patterns=patterns)
        print(
            f"   {label:<16}: detected {res.count(FaultStatus.DETECTED)}, "
            f"undetectable {res.count(FaultStatus.UNDETECTABLE)}, "
            f"aborted {res.count(FaultStatus.ABORTED)}, "
            f"patterns {res.patterns_before_compaction} -> {len(res.vectors)}, "
            f"CPU {res.cpu_time:.2f} s"
        )


if __name__ == "__main__":
    main()
