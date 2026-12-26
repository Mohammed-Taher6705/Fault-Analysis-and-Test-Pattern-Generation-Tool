"""Effect of the random tail and of the seed on the ATPG results (report section 8).

Run from the repo root, best with nothing else running (it measures CPU time):
    python scripts/tail_and_seeds.py                       (all circuits, seed 1)
    python scripts/tail_and_seeds.py c1908 --seeds 10      (seeds 1 to 10)
    python scripts/tail_and_seeds.py c1908 --no-tail       (without the tail)

Prints one CSV row per run; --csv also writes them to a file. A run has the
300 s budget of a Python submission. All circuits take about 5 minutes per
seed with the tail, and about 20 minutes without it.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

from fatag import atpg
from fatag.coverage import compute_coverage
from fatag.model import Config
from fatag.parser import read_bench

ALL = "c17 c432 c499 c880 c1355 c1908 c2670 c3540 c5315 c6288 c7552".split()
COLUMNS = [
    "circuit",
    "seed",
    "tail",
    "faults",
    "detected",
    "undetectable",
    "aborted",
    "patterns_before",
    "patterns_after",
    "cpu_s",
]


def run(name: str, seed: int, tail: bool, time_limit: float = 300.0) -> dict:
    """One full ATPG run as a CSV row."""
    path = Path(f"benchmarks/{name}.bench")
    config = Config(netlist=path, seed=seed, time_limit=time_limit)
    saved = atpg.TAIL_PATTERNS
    try:
        if not tail:
            atpg.TAIL_PATTERNS = 0
        result = atpg.run_atpg(config, read_bench(path), [], atpg.RANDOM_PATTERNS)
    finally:
        atpg.TAIL_PATTERNS = saved
    cov = compute_coverage(result)
    values = [
        name,
        seed,
        "yes" if tail else "no",
        cov.total,
        cov.detected,
        cov.undetectable,
        cov.aborted,
        result.patterns_before_compaction,
        len(result.vectors),
        f"{result.cpu_time:.2f}",
    ]
    return dict(zip(COLUMNS, values, strict=True))


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("circuits", nargs="*", default=ALL)
    p.add_argument("--seeds", type=int, default=1, help="run seeds 1 to N")
    p.add_argument("--no-tail", action="store_true", help="skip the random tail")
    p.add_argument("--time-limit", type=float, default=300.0, help="CPU s per run")
    p.add_argument("--csv", type=Path, help="also write the rows to this file")
    args = p.parse_args()

    rows = []
    print(",".join(COLUMNS))
    for name in args.circuits:
        for seed in range(1, args.seeds + 1):
            row = run(name, seed, not args.no_tail, args.time_limit)
            rows.append(row)
            print(",".join(str(v) for v in row.values()), flush=True)
    if args.csv:
        with args.csv.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
