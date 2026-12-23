from pathlib import Path

import pytest

from fatag.atpg import RANDOM_PATTERNS, run_atpg
from fatag.model import Config, FaultStatus
from fatag.parser import read_bench

BENCH = Path(__file__).resolve().parent.parent / "benchmarks"
REFERENCE = {"c432": (524, 4), "c499": (758, 8)}  # name: (T, redundant R)


@pytest.mark.parametrize("name", REFERENCE)
def test_checkpoint2_against_reference(name):
    total, redundant = REFERENCE[name]
    path = BENCH / f"{name}.bench"
    result = run_atpg(Config(netlist=path), read_bench(path), [], RANDOM_PATTERNS)
    assert len(result.evaluated.faults) == total
    # every detectable fault is detected
    assert result.count(FaultStatus.DETECTED) == total - redundant
    # never more undetectable faults than really exist (FR6)
    assert result.count(FaultStatus.UNDETECTABLE) <= redundant
