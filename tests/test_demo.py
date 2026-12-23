import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_demo_runs_all_three_parts():
    done = subprocess.run(
        [
            sys.executable,
            "scripts/demo.py",
            "--large",
            "benchmarks/c432.bench",
            "--time-limit",
            "5",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "ERROR E05" in done.stdout
    assert "Demo OK." in done.stdout
