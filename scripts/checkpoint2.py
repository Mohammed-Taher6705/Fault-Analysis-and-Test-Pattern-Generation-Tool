"""Checkpoint 2: c432 and c499 coverage against reference values.

Reference: the classic ISCAS'85 figures from the ATPG literature, i.e. the
collapsed fault count T and the number R of redundant faults (faults no test
can detect). A correct ATPG detects every other fault (D = T - R), never
calls more than R faults undetectable (FR6), and reaches TC = 100% once all
R redundancies are proven. Aborted faults are then exactly the redundancies
the search could not prove within its limits.

Run from the repo root:
    python scripts/checkpoint2.py
    python scripts/checkpoint2.py --backtrack-limit 20000   (prove them all)
"""

from __future__ import annotations

import argparse
from pathlib import Path

from fatag.atpg import RANDOM_PATTERNS, run_atpg
from fatag.coverage import compute_coverage
from fatag.model import Config, FaultStatus
from fatag.parser import read_bench

REFERENCE = {"c432": (524, 4), "c499": (758, 8)}  # name: (T, redundant R)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--backtrack-limit", type=int, default=1000)
    p.add_argument("--time-limit", type=float, default=300.0)
    p.add_argument("--seed", type=int, default=1)
    args = p.parse_args()

    ok = True
    print(
        f"{'':6} {'T':>5} {'T ref':>5} {'R ref':>5} {'D':>5} {'U':>3} {'A':>3}"
        f"  {'FC':>7} {'TC':>7} {'AE':>7}  checks"
    )
    for name, (ref_total, ref_redundant) in REFERENCE.items():
        path = Path("benchmarks") / f"{name}.bench"
        config = Config(
            netlist=path,
            seed=args.seed,
            time_limit=args.time_limit,
            backtrack_limit=args.backtrack_limit,
        )
        result = run_atpg(config, read_bench(path), [], RANDOM_PATTERNS)
        cov = compute_coverage(result)
        d = result.count(FaultStatus.DETECTED)
        u = result.count(FaultStatus.UNDETECTABLE)
        a = result.count(FaultStatus.ABORTED)
        checks = {
            "fault count": cov.total == ref_total,
            "all detectable found": d == ref_total - ref_redundant,
            "no false redundancy": u <= ref_redundant,
        }
        ok &= all(checks.values())
        failed = [k for k, passed in checks.items() if not passed]
        print(
            f"{name:6} {cov.total:>5} {ref_total:>5} {ref_redundant:>5} {d:>5}"
            f" {u:>3} {a:>3}  {cov.fault_coverage:>7} {cov.test_coverage:>7}"
            f" {cov.atpg_effectiveness:>7}  {'OK' if ok and not failed else failed}"
        )
        if a:
            print(
                f"{'':6} {a} aborted = redundancies not proven within "
                f"{args.backtrack_limit} backtracks"
            )
    print("Checkpoint 2 passed." if ok else "Checkpoint 2 FAILED.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
