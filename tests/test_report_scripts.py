"""The scripts behind the seed, random-tail and SAT results of the report."""

from pathlib import Path

import pytest

from fatag.faults import evaluated_fault_list
from fatag.parser import read_bench
from fatag.verify import exhaustive_detectable
from scripts.tail_and_seeds import run


def test_run_with_and_without_tail():
    for tail in (True, False):
        row = run("c17", 1, tail)
        assert (row["detected"], row["undetectable"], row["aborted"]) == (22, 0, 0)
        assert row["tail"] == ("yes" if tail else "no")


@pytest.mark.parametrize(
    "name", ["examples/redundant_demo", "examples/xor3_bug", "benchmarks/c17"]
)
def test_sat_agrees_with_brute_force(name):
    pytest.importorskip("pysat")
    from scripts.sat_check import testable

    circuit = read_bench(Path(f"{name}.bench"))
    for fault in evaluated_fault_list(circuit, "none").faults:
        has_test = exhaustive_detectable(circuit, fault) is not None
        assert testable(circuit, fault) == has_test
