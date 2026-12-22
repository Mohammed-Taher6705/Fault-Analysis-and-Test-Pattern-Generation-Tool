import csv
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_benchmark_script_on_c17(tmp_path):
    subprocess.run(
        [
            sys.executable,
            "scripts/run_benchmarks.py",
            "benchmarks/c17.bench",
            "--time-limit",
            "5",
            "--out-dir",
            str(tmp_path),
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    with (tmp_path / "benchmarks.csv").open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 1
    row = rows[0]
    assert row["circuit"] == "c17"
    assert (row["pis"], row["pos"], row["gates"], row["faults"]) == (
        "5",
        "2",
        "6",
        "22",
    )
    assert (row["detected"], row["undetectable"], row["aborted"]) == ("22", "0", "0")
    assert row["fc"] == row["tc"] == row["ae"] == "100.00"
    md = (tmp_path / "benchmarks.md").read_text(encoding="utf-8")
    assert md.count("\n") == 3  # header, separator, one row
