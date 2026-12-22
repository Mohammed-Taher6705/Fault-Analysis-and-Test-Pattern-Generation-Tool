"""Coverage vs patterns: random-only against the full ATPG (report section 7).

Run from the repo root:
    python scripts/compare_random.py                     (c432 c499 c880 c1908)
    python scripts/compare_random.py benchmarks/c17.bench --time-limit 10

Writes into --out-dir (default results/):
    coverage_<circuit>.png  both curves on one graph
    random_vs_dalg.csv      one row per circuit
Needs matplotlib:  pip install -e ".[bench]"
"""

from __future__ import annotations

import argparse
import csv
import random
import time
from pathlib import Path

from fatag.atpg import RANDOM_PATTERNS, run_atpg
from fatag.coverage import compute_coverage, percent
from fatag.faults import evaluated_fault_list
from fatag.model import Circuit, Config, Result
from fatag.parser import read_bench
from fatag.random_phase import random_phase

DEFAULT = ["c432", "c499", "c880", "c1908"]
RANDOM_ONLY_CAP = 16384  # random vectors tried in the random-only run
BLUE, ORANGE = "#257de0", "#f47230"  # ATPG, random-only
COLUMNS = [
    "circuit",
    "faults",
    "random_vectors",
    "random_fc",
    "atpg_patterns",
    "atpg_fc",
    "atpg_tc",
    "atpg_ae",
]

Curve = list[tuple[int, float]]  # (patterns applied, FC %)


def atpg_curve(result: Result) -> Curve:
    """FC after each final ATPG vector, from the detection table.

    detected_by[fault][0] is the first final vector that detects the fault,
    so counting faults per first index gives the curve with no new simulation.
    """
    total = len(result.evaluated.faults)
    hits = [0] * len(result.vectors)
    for found in result.detected_by.values():
        hits[found[0]] += 1
    curve, done = [], 0
    for i, n in enumerate(hits, start=1):
        done += n
        curve.append((i, 100 * done / total))
    return curve


def random_curve(circuit: Circuit, config: Config, cap: int) -> tuple[Curve, int, int]:
    """Random vectors only: (curve, vectors tried, faults detected).

    min_gain=0 turns off the "stop below 1% gain" rule, so the run goes on
    to the cap (or until every fault is detected, or the time limit).
    """
    evaluated = evaluated_fault_list(circuit, config.collapse)
    total = len(evaluated.faults)
    phase = random_phase(
        circuit,
        evaluated,
        random.Random(config.seed),
        max_vectors=cap,
        min_gain=0.0,
        deadline=time.process_time() + config.time_limit,
    )
    curve = [(b.vectors_tried, 100 * b.total_detected / total) for b in phase.blocks]
    return curve, phase.tried, len(phase.detected)


def plot(name: str, atpg: Curve, rand: Curve, path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")  # write files only, never open a window
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(6.4, 4))
    for points, color, label in (
        (rand, ORANGE, "Random only"),
        (atpg, BLUE, "Random phase + D-algorithm"),
    ):
        xs, ys = zip(*points, strict=True)
        ax.plot(xs, ys, color=color, linewidth=2, label=label)
        ax.annotate(
            f"{ys[-1]:.2f}% ({xs[-1]})",
            (xs[-1], ys[-1]),
            textcoords="offset points",
            xytext=(4, 0),
            va="center",
            fontsize=9,
            color="#191919",
        )
    ax.set_xscale("log")
    ax.set_xlabel("Test patterns applied (log scale)")
    ax.set_ylabel("Fault coverage (%)")
    ax.set_title(f"{name}: fault coverage vs number of patterns")
    ax.grid(True, color="#e5e5e5", linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.legend(frameon=False, loc="lower right")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("netlists", nargs="*", type=Path)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--time-limit", type=float, default=300.0, help="CPU s per run")
    p.add_argument("--cap", type=int, default=RANDOM_ONLY_CAP)
    p.add_argument("--out-dir", type=Path, default=Path("results"))
    args = p.parse_args()

    paths = args.netlists or [Path(f"benchmarks/{n}.bench") for n in DEFAULT]
    args.out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for path in paths:
        circuit = read_bench(path)
        config = Config(netlist=path, seed=args.seed, time_limit=args.time_limit)
        result = run_atpg(config, circuit, [], RANDOM_PATTERNS)
        cov = compute_coverage(result)
        rand, tried, found = random_curve(circuit, config, args.cap)
        plot(
            path.stem,
            atpg_curve(result),
            rand,
            args.out_dir / f"coverage_{path.stem}.png",
        )
        row = {
            "circuit": path.stem,
            "faults": cov.total,
            "random_vectors": tried,
            "random_fc": percent(found, cov.total).rstrip("%"),
            "atpg_patterns": len(result.vectors),
            "atpg_fc": cov.fault_coverage.rstrip("%"),
            "atpg_tc": cov.test_coverage.rstrip("%"),
            "atpg_ae": cov.atpg_effectiveness.rstrip("%"),
        }
        rows.append(row)
        print(
            f"{path.stem:>6}: random {row['random_fc']}% with {tried} vectors, "
            f"ATPG {row['atpg_fc']}% with {row['atpg_patterns']} patterns"
        )
    with (args.out_dir / "random_vs_dalg.csv").open(
        "w", newline="", encoding="utf-8"
    ) as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
