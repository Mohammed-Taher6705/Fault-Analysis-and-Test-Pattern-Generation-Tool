"""FR2: two- and three-valued simulation match the golden c17 outputs.

Goes through the real parser, from a file on disk, for both copies of c17:
the spec's (G...gat names) and the one in benchmarks/ (N... names).
"""

from pathlib import Path

import pytest

from fatag.model import Vector
from fatag.parser import read_bench
from fatag.sim2 import simulate
from fatag.sim3 import simulate3
from tests import c17_golden as g

BENCHMARK_C17 = Path(__file__).parent.parent / "benchmarks" / "c17.bench"
INPUTS = list(g.TRUTH_TABLE)
VECTORS = [Vector(b) for b in INPUTS]


@pytest.fixture(params=["spec", "benchmarks"])
def c17_file(request, c17_path):
    return c17_path if request.param == "spec" else BENCHMARK_C17


def test_two_valued(c17_file):
    outputs = simulate(read_bench(c17_file), VECTORS)
    assert dict(zip(INPUTS, outputs, strict=True)) == g.TRUTH_TABLE


def test_three_valued(c17_file):
    outputs = simulate3(read_bench(c17_file), VECTORS)
    assert dict(zip(INPUTS, outputs, strict=True)) == g.TRUTH_TABLE


def test_three_valued_with_x(c17_file):
    assert simulate3(read_bench(c17_file), [Vector("1X1XX")]) == ["1X"]
