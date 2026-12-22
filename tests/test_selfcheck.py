from pathlib import Path

import pytest

from fatag.atpg import RANDOM_PATTERNS, run_atpg
from fatag.faultsim import run_fault_simulation
from fatag.model import Config, Vector
from fatag.parser import read_bench
from fatag.report import render
from fatag.selfcheck import check_report

BENCH = Path(__file__).resolve().parent.parent / "benchmarks"


def atpg_result(name, **options):
    path = BENCH / f"{name}.bench"
    config = Config(netlist=path, **options)
    return run_atpg(config, read_bench(path), [], RANDOM_PATTERNS)


@pytest.mark.parametrize("options", [{}, {"collapse": "none"}, {"drop": False}])
@pytest.mark.parametrize("name", ["c17", "c432", "c880"])
def test_real_atpg_reports_pass(name, options):
    result = atpg_result(name, **options)
    assert check_report(result, render(result)) == []


def test_faultsim_report_passes():
    path = BENCH / "c17.bench"
    config = Config(netlist=path, mode="faultsim")
    vectors = [Vector("10101"), Vector("0XX11")]
    result = run_fault_simulation(config, read_bench(path), vectors)
    assert check_report(result, render(result)) == []


@pytest.fixture
def c17():
    result = atpg_result("c17")
    return result, render(result)


@pytest.mark.parametrize(
    "old, new, words",
    [
        ("Faults detected      : 22", "Faults detected      : 21", "D + U + A"),
        ("NAND:6", "NAND:5", "Gates"),
        ("(FC)         : 100.00%", "(FC)         : 99.00%", "FC is"),
        (
            "Uncollapsed SA0              : 17",
            "Uncollapsed SA0              : 16",
            "SA0 + SA1",
        ),
    ],
)
def test_tampered_report_is_caught(c17, old, new, words):
    result, text = c17
    assert old in text
    problems = check_report(result, text.replace(old, new))
    assert any(words in p for p in problems), problems


def test_missing_vector_is_caught(c17):
    result, text = c17
    lines = text.splitlines()
    last = max(i for i, line in enumerate(lines) if line.startswith("   v"))
    problems = check_report(result, "\n".join(lines[:last]) + "\n")
    assert any("vectors listed" in p for p in problems), problems
