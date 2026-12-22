"""Step 2: every ISCAS'85 benchmark parses, simulates and runs through the CLI.

The counts below are what our converted netlists contain (benchmarks/*.bench).
c2670 has 1269 gates here, not the 1193 in the spec, because logikbench's
Verilog adds buffers.

The CLI runs ATPG by default, so the CLI test uses a short --time-limit to
keep the suite fast; faults left when the budget runs out are aborted.
"""

from __future__ import annotations

import random
from pathlib import Path

import pytest

from fatag.atpg import RANDOM_PATTERNS, run_atpg
from fatag.cli import main
from fatag.coverage import compute_coverage
from fatag.model import Config, Vector
from fatag.parser import read_bench
from fatag.sim2 import simulate
from fatag.sim3 import simulate3

BENCH_DIR = Path(__file__).resolve().parent.parent / "benchmarks"

# name: (primary inputs, primary outputs, gates)
EXPECTED = {
    "c17": (5, 2, 6),
    "c432": (36, 7, 160),
    "c499": (41, 32, 202),
    "c880": (60, 26, 383),
    "c1355": (41, 32, 546),
    "c1908": (33, 25, 880),
    "c2670": (233, 140, 1269),
    "c3540": (50, 22, 1669),
    "c5315": (178, 123, 2307),
    "c6288": (32, 32, 2416),
    "c7552": (207, 108, 3513),
}


def test_every_bench_file_is_listed():
    """A new or renamed file in benchmarks/ must be added to EXPECTED."""
    assert {p.stem for p in BENCH_DIR.glob("*.bench")} == set(EXPECTED)


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_parses_with_expected_counts(name):
    circuit = read_bench(BENCH_DIR / f"{name}.bench")
    counts = (len(circuit.pis), len(circuit.pos), len(circuit.gates))
    assert counts == EXPECTED[name]


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_sim2_and_sim3_agree_on_random_vectors(name):
    """64 random complete vectors: the 3-valued simulator must give the
    same 0/1 outputs as the 2-valued one (no X anywhere)."""
    circuit = read_bench(BENCH_DIR / f"{name}.bench")
    rng = random.Random(1)
    n = len(circuit.pis)
    vectors = [Vector("".join(rng.choice("01") for _ in range(n))) for _ in range(64)]
    out2 = simulate(circuit, vectors)
    out3 = simulate3(circuit, vectors)
    assert out2 == out3
    assert all(len(row) == len(circuit.pos) for row in out2)


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_all_x_input_gives_no_crash(name):
    """An all-X vector must simulate without errors in sim3."""
    circuit = read_bench(BENCH_DIR / f"{name}.bench")
    (row,) = simulate3(circuit, [Vector("X" * len(circuit.pis))])
    assert set(row) <= {"0", "1", "X"}


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_cli_exits_zero(name, tmp_path, capsys):
    out = tmp_path / f"{name}.report.txt"
    argv = [str(BENCH_DIR / f"{name}.bench"), "--out", str(out), "--time-limit", "2"]
    code = main(argv)
    assert code == 0
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize(
    "name, target", [("c432", 99), ("c499", 99), ("c880", 99), ("c1908", 98)]
)
def test_step3_gate(name, target):
    path = Path(f"benchmarks/{name}.bench")
    result = run_atpg(Config(netlist=path), read_bench(path), [], RANDOM_PATTERNS)
    cov = compute_coverage(result)
    assert float(cov.test_coverage.rstrip("%")) >= target
    assert float(cov.atpg_effectiveness.rstrip("%")) >= target
