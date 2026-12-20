"""Tests for fatag/coverage.py (spec §4.4, §8.2 section 4, §8.3)."""

from decimal import Decimal
from pathlib import Path

import pytest

from fatag.atpg import RANDOM_PATTERNS, run_atpg
from fatag.coverage import compute_coverage, driver_type, fault_level, percent
from fatag.faults import build_fault_list, evaluated_fault_list, fault_label
from fatag.model import Config, FaultStatus, GateType, Result
from fatag.parser import parse_bench, read_bench
from tests import c17_golden as g

BENCHMARKS = Path(__file__).parent.parent / "benchmarks"
D, U, A, OPEN = (
    FaultStatus.DETECTED,
    FaultStatus.UNDETECTABLE,
    FaultStatus.ABORTED,
    FaultStatus.UNTESTED,
)

# n is a PO and also feeds y, so n gets a branch n->y and a PO tap n->PO.
PO_TAP = """\
INPUT(a)
INPUT(b)
OUTPUT(n)
OUTPUT(y)
n = NOT(a)
y = AND(n, b)
"""


def config(**kw):
    return Config(netlist=Path("x.bench"), **kw)


def result_with(circuit, statuses, collapse="none"):
    """A Result whose evaluated faults get the given statuses, in order."""
    evaluated = evaluated_fault_list(circuit, collapse)
    r = Result(
        config=config(collapse=collapse),
        circuit=circuit,
        uncollapsed=build_fault_list(circuit),
        evaluated=evaluated,
    )
    for fault, status in zip(evaluated.faults, statuses, strict=True):
        r.status[fault.id] = status
    return r


@pytest.fixture
def c17():
    return parse_bench(g.C17_BENCH, "c17")


# ---------------------------------------------------------------------------
# percent(): two decimals, half-up, N/A
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("part", "whole", "text"),
    [
        (22, 22, "100.00%"),
        (0, 5, "0.00%"),
        (2, 3, "66.67%"),
        (1, 3, "33.33%"),
        (1, 8, "12.50%"),
        (1, 800, "0.13%"),  # 0.125 -> 0.13: half-up, not round-half-even
        (5, 800, "0.63%"),  # 0.625 -> 0.63
        (0, 0, "N/A"),
    ],
)
def test_percent(part, whole, text):
    assert percent(part, whole) == text


# ---------------------------------------------------------------------------
# The three metrics
# ---------------------------------------------------------------------------


def test_formulas_on_a_hand_made_result():
    c = parse_bench(PO_TAP)  # 4 nets + 2 branches = 6 lines, 12 faults
    statuses = [D] * 7 + [U] * 2 + [A] * 2 + [OPEN]
    cov = compute_coverage(result_with(c, statuses))
    assert (cov.total, cov.detected, cov.undetectable, cov.aborted) == (12, 7, 2, 2)
    assert cov.fault_coverage == "58.33%"  # 7 / 12
    assert cov.test_coverage == "70.00%"  # 7 / (12 - 2)
    assert cov.atpg_effectiveness == "75.00%"  # (7 + 2) / 12


def test_all_undetectable_gives_na_test_coverage():
    c = parse_bench(PO_TAP)
    cov = compute_coverage(result_with(c, [U] * 12))
    assert cov.fault_coverage == "0.00%"
    assert cov.test_coverage == "N/A"  # T - U = 0
    assert cov.atpg_effectiveness == "100.00%"


def test_c17_sample_report_section(c17):
    """Matches the spec's sample report (§8.2) for c17."""
    cov = compute_coverage(run_atpg(config(), c17, []))
    assert cov.report_lines() == [
        "4. FAULT COVERAGE ANALYSIS",
        "   Fault coverage (FC)         : 100.00%",
        "   Test coverage (TC)          : 100.00%",
        "   ATPG effectiveness (AE)     : 100.00%",
        "   SA0 fault coverage          : 100.00%",
        "   SA1 fault coverage          : 100.00%",
        "   Coverage by driver type     : INPUT:100.00% NAND:100.00%",
        "   Coverage by level           : L0:100.00% L1:100.00% L2:100.00% L3:100.00%",
    ]


# ---------------------------------------------------------------------------
# Categories
# ---------------------------------------------------------------------------


def test_driver_type_rules():
    c = parse_bench(PO_TAP)
    types = {
        fault_label(f, c): driver_type(c, f).value for f in build_fault_list(c).faults
    }
    assert types["a SA0"] == "INPUT"  # stem of a PI
    assert types["n SA0"] == "NOT"  # stem: the gate driving n
    assert types["n->y SA0"] == "AND"  # branch: the gate at its sink
    assert types["n->PO SA0"] == "NOT"  # PO tap: the driver type
    assert types["y SA1"] == "AND"


def test_level_is_the_stem_level(c17):
    levels = {
        fault_label(f, c17): fault_level(c17, f) for f in build_fault_list(c17).faults
    }
    assert levels["G1gat SA0"] == 0
    assert levels["G11gat->G16gat SA1"] == 1  # branch: level of its stem G11gat
    assert levels["G23gat SA0"] == 3


def test_types_with_no_faults_are_left_out(c17):
    cov = compute_coverage(run_atpg(config(), c17, []))
    assert set(cov.by_driver) == {GateType.INPUT, GateType.NAND}


def test_sa0_sa1_split(c17):
    full = evaluated_fault_list(c17, "none")
    statuses = [D if f.stuck_at == 0 else OPEN for f in full.faults]
    cov = compute_coverage(result_with(c17, statuses))
    assert cov.by_stuck_at[0].coverage == "100.00%"
    assert cov.by_stuck_at[1].coverage == "0.00%"
    assert cov.fault_coverage == "50.00%"  # 17 of 34


@pytest.mark.parametrize("collapse", ["equiv", "none"])
def test_categories_add_up_on_c432(collapse):
    """§8.3: category totals sum to T, and their detected counts to D."""
    circuit = read_bench(BENCHMARKS / "c432.bench")
    result = run_atpg(config(collapse=collapse), circuit, [], RANDOM_PATTERNS)
    cov = compute_coverage(result)
    assert cov.total == len(result.evaluated.faults)
    assert cov.detected + cov.undetectable + cov.aborted == cov.total
    for groups in (cov.by_stuck_at, cov.by_driver, cov.by_level):
        assert sum(t.total for t in groups.values()) == cov.total
        assert sum(t.detected for t in groups.values()) == cov.detected
    # weighted category coverage gives back the overall figure
    weighted = (
        sum(Decimal(t.coverage.rstrip("%")) * t.total for t in cov.by_level.values())
        / cov.total
    )
    overall = Decimal(cov.fault_coverage.rstrip("%"))
    assert abs(weighted - overall) < Decimal("0.01")


def test_faultsim_result_counts_untested_in_total(c17, tmp_path):
    from fatag.faultsim import run_fault_simulation
    from fatag.model import Vector

    r = run_fault_simulation(config(), c17, [Vector("00111"), Vector("10100")])
    cov = compute_coverage(r)
    assert cov.total == 22
    assert cov.undetectable == cov.aborted == 0
    assert cov.fault_coverage == percent(cov.detected, 22)
