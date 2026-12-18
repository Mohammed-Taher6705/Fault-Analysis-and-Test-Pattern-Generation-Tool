"""Time the fault simulator (checklist Step 2; report §7).

Run from the repo root:
    python scripts/time_faultsim.py                       (c1908 and c7552)
    python scripts/time_faultsim.py c432 c880 --vectors 5000 --repeat 5

For each circuit: parse, build the collapsed fault list, make N random
vectors from --seed, then time fault_simulate with dropping and with
--no-drop. CPU time is time.process_time() (user + system, as §9.3 asks);
each mode runs --repeat times and the fastest run is kept, which hides
one-off noise from other programs. The table is printed and also written
as CSV (default report/faultsim_timing.csv) for the written report.
"""

from __future__ import annotations

import argparse
import csv
import platform
import random
import sys
import time
from pathlib import Path

from fatag.faults import evaluated_fault_list
from fatag.faultsim import detected_ids, fault_simulate
from fatag.model import Vector
from fatag.parser import read_bench

COLUMNS = [
    "circuit",
    "gates",
    "faults",
    "vectors",
    "detected",
    "fc_percent",
    "cpu_drop_s",
    "cpu_nodrop_s",
    "speedup",
]


def random_vectors(n_pis: int, count: int, seed: int) -> list[Vector]:
    rng = random.Random(seed)
    return [
        Vector("".join(rng.choice("01") for _ in range(n_pis))) for _ in range(count)
    ]


def best_cpu_time(run, repeat: int) -> tuple[float, object]:
    """Fastest CPU time over `repeat` runs, and the last run's result."""
    best = float("inf")
    result = None
    for _ in range(repeat):
        start = time.process_time()
        result = run()
        best = min(best, time.process_time() - start)
    return best, result


def time_circuit(name: str, n_vectors: int, seed: int, repeat: int) -> dict:
    circuit = read_bench(Path("benchmarks") / f"{name}.bench")
    faults = evaluated_fault_list(circuit, "equiv")
    vectors = random_vectors(len(circuit.pis), n_vectors, seed)

    cpu_drop, dropped = best_cpu_time(
        lambda: fault_simulate(circuit, faults, vectors, drop=True), repeat
    )
    cpu_full, full = best_cpu_time(
        lambda: fault_simulate(circuit, faults, vectors, drop=False), repeat
    )
    detected = len(detected_ids(dropped))
    # Sanity check: dropping must never change which faults are detected.
    assert detected_ids(dropped) == detected_ids(full), name

    return {
        "circuit": name,
        "gates": len(circuit.gates),
        "faults": len(faults.faults),
        "vectors": n_vectors,
        "detected": detected,
        "fc_percent": f"{100 * detected / len(faults.faults):.2f}",
        "cpu_drop_s": f"{cpu_drop:.3f}",
        "cpu_nodrop_s": f"{cpu_full:.3f}",
        "speedup": f"{cpu_full / cpu_drop:.1f}x" if cpu_drop > 0 else "N/A",
    }


def main() -> None:
    p = argparse.ArgumentParser(description="Time the FaTA-G fault simulator.")
    p.add_argument("circuits", nargs="*", default=["c1908", "c7552"])
    p.add_argument("--vectors", type=int, default=1000, help="random vectors")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--repeat", type=int, default=3, help="keep the fastest run")
    p.add_argument("--csv", type=Path, default=Path("report/faultsim_timing.csv"))
    args = p.parse_args()

    print(f"Python {platform.python_version()} on {platform.platform()}")
    print(f"{args.vectors} random vectors, seed {args.seed}, best of {args.repeat}")
    print("Collapsed fault list, 64 vectors per block\n")
    header = (
        f"{'circuit':<8} {'gates':>6} {'faults':>7} {'detected':>9} {'FC %':>7} "
        f"{'drop (s)':>9} {'no-drop (s)':>12} {'speedup':>8}"
    )
    print(header)
    print("-" * len(header))
    rows = []
    for name in args.circuits:
        row = time_circuit(name, args.vectors, args.seed, args.repeat)
        rows.append(row)
        print(
            f"{row['circuit']:<8} {row['gates']:>6} {row['faults']:>7} "
            f"{row['detected']:>9} {row['fc_percent']:>7} {row['cpu_drop_s']:>9} "
            f"{row['cpu_nodrop_s']:>12} {row['speedup']:>8}",
            flush=True,
        )

    args.csv.parent.mkdir(parents=True, exist_ok=True)
    with args.csv.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nSaved {args.csv}")


if __name__ == "__main__":
    sys.exit(main())
