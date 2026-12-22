"""Run the full ATPG on every ISCAS'85 benchmark and save the results.

Run from the repo root:
    python scripts/run_benchmarks.py                     (all, 300 s each)
    python scripts/run_benchmarks.py --time-limit 10     (quick run)
    python scripts/run_benchmarks.py benchmarks/c432.bench benchmarks/c499.bench

Writes into --out-dir (default results/):
    benchmarks.csv  one row per circuit (graphs, report section 7)
    benchmarks.md   the same rows as a Markdown table
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

from fatag.atpg import RANDOM_PATTERNS, run_atpg
from fatag.coverage import compute_coverage
from fatag.model import Config, FaultStatus
from fatag.parser import read_bench

COLUMNS = [
    "circuit",
    "pis",
    "pos",
    "gates",
    "depth",
    "faults",
    "detected",
    "undetectable",
    "aborted",
    "fc",
    "tc",
    "ae",
    "patterns_before",
    "patterns_after",
    "cpu_s",
]


def circuit_number(path: Path) -> int:
    """c17 -> 17, so circuits sort by size, not alphabetically (c1355 < c17)."""
    digits = path.stem[1:]
    return int(digits) if digits.isdigit() else 0


def benchmark(path: Path, seed: int, time_limit: float) -> dict[str, object]:
    """Run ATPG on one netlist exactly as fata-g does; return one CSV row."""
    circuit = read_bench(path)
    config = Config(netlist=path, seed=seed, time_limit=time_limit)
    result = run_atpg(config, circuit, [], RANDOM_PATTERNS)
    cov = compute_coverage(result)
    return {
        "circuit": path.stem,
        "pis": len(circuit.pis),
        "pos": len(circuit.pos),
        "gates": len(circuit.gates),
        "depth": circuit.depth,
        "faults": cov.total,
        "detected": result.count(FaultStatus.DETECTED),
        "undetectable": result.count(FaultStatus.UNDETECTABLE),
        "aborted": result.count(FaultStatus.ABORTED),
        "fc": cov.fault_coverage.rstrip("%"),
        "tc": cov.test_coverage.rstrip("%"),
        "ae": cov.atpg_effectiveness.rstrip("%"),
        "patterns_before": result.patterns_before_compaction,
        "patterns_after": len(result.vectors),
        "cpu_s": f"{result.cpu_time:.2f}",
    }


def write_csv(rows: list[dict[str, object]], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def write_markdown(rows: list[dict[str, object]], path: Path) -> None:
    lines = ["| " + " | ".join(COLUMNS) + " |", "|" + "---|" * len(COLUMNS)]
    lines += ["| " + " | ".join(str(r[c]) for c in COLUMNS) + " |" for r in rows]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("netlists", nargs="*", type=Path, help="default: all benchmarks")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--time-limit", type=float, default=300.0, help="CPU s/circuit")
    p.add_argument("--out-dir", type=Path, default=Path("results"))
    args = p.parse_args()

    paths = args.netlists or sorted(
        Path("benchmarks").glob("*.bench"), key=circuit_number
    )
    args.out_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, object]] = []
    for path in paths:
        print(f"{path.stem:>6} ...", end=" ", flush=True)
        row = benchmark(path, args.seed, args.time_limit)
        rows.append(row)
        print(f"FC {row['fc']}%  TC {row['tc']}%  AE {row['ae']}%  {row['cpu_s']} s")
        # Save after every circuit, so a crash late in a long run keeps the rest.
        write_csv(rows, args.out_dir / "benchmarks.csv")
        write_markdown(rows, args.out_dir / "benchmarks.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
