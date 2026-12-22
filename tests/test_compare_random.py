import csv
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def test_compare_random_on_c17(tmp_path):
    pytest.importorskip("matplotlib")
    subprocess.run(
        [
            sys.executable,
            "scripts/compare_random.py",
            "benchmarks/c17.bench",
            "--time-limit",
            "5",
            "--cap",
            "256",
            "--out-dir",
            str(tmp_path),
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )
    with (tmp_path / "random_vs_dalg.csv").open(newline="", encoding="utf-8") as f:
        (row,) = csv.DictReader(f)
    assert row["circuit"] == "c17"
    assert row["faults"] == "22"
    assert row["random_fc"] == row["atpg_fc"] == "100.00"
    assert (tmp_path / "coverage_c17.png").stat().st_size > 0
