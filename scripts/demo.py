"""Demo: c17 end to end, one error case, one large benchmark.

Run from the repo root:
    python scripts/demo.py --pause     (Enter between parts, for presenting)
    python scripts/demo.py --large benchmarks/c1908.bench --time-limit 30

Report files go to demo_out/ (ignored by git). Exit code 0 only if every
part behaved as expected: exit 0, exit 3 with no report, exit 0.
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

OUT = Path("demo_out")
# c is used but never driven -> E05 on line 4, exit 3, no report
BAD_NETLIST = "INPUT(a)\nINPUT(b)\nOUTPUT(y)\ny = NAND(a, c)\n"
SUMMARY_KEYS = {
    "Primary inputs",
    "Gates",
    "Collapsed faults",
    "Patterns (after compaction)",
    "Faults detected",
    "Undetectable",
    "Aborted",
    "Fault coverage (FC)",
    "Test coverage (TC)",
    "ATPG effectiveness (AE)",
    "CPU time (s)",
}


def fata_g(*args: object) -> subprocess.CompletedProcess[str]:
    print("$ fata-g " + " ".join(str(a) for a in args), flush=True)
    cmd = [sys.executable, "-m", "fatag.cli", *(str(a) for a in args)]
    return subprocess.run(cmd, capture_output=True, text=True)


def part(title: str, pause: bool) -> None:
    if pause:
        input("\n[press Enter] ")
    print(f"\n========== {title} ==========")


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--pause", action="store_true", help="wait for Enter")
    p.add_argument("--large", type=Path, default=Path("benchmarks/c7552.bench"))
    p.add_argument("--time-limit", default="60")
    args = p.parse_args()
    OUT.mkdir(exist_ok=True)

    part("1. c17 end to end: parse, fault list, ATPG, report", args.pause)
    c17 = fata_g(
        "benchmarks/c17.bench",
        "--out",
        OUT / "c17.report.txt",
        "--json",
        OUT / "c17.report.json",
    )
    print(c17.stdout)
    print(f"exit code {c17.returncode}; wrote {OUT / 'c17.report.txt'} and .json")

    part("2. Error case: undriven net", args.pause)
    bad = OUT / "bad.bench"
    bad.write_text(BAD_NETLIST, encoding="utf-8")
    print(BAD_NETLIST)
    bad_report = OUT / "bad.report.txt"
    err = fata_g(bad, "--out", bad_report, "--json", OUT / "bad.report.json")
    print(err.stderr, end="")
    print(f"exit code {err.returncode}; report written: {bad_report.exists()}")

    part(
        f"3. Large benchmark: {args.large.stem}, {args.time_limit} s budget", args.pause
    )
    big = fata_g(
        args.large,
        "--time-limit",
        args.time_limit,
        "--out",
        OUT / f"{args.large.stem}.report.txt",
        "--json",
        OUT / f"{args.large.stem}.report.json",
    )
    for line in big.stdout.splitlines():
        if line.split(":")[0].strip() in SUMMARY_KEYS:
            print(line)
    print(f"exit code {big.returncode}")

    ok = (c17.returncode, err.returncode, big.returncode) == (0, 3, 0)
    ok = ok and not bad_report.exists()
    print("\nDemo OK." if ok else "\nDemo did NOT behave as expected.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
