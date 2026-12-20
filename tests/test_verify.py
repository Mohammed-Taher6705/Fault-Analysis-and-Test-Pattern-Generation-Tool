"""Independent checks of ATPG vectors and redundancy proofs (fatag/verify.py).

- every D-algorithm test cube detects its fault, whatever its X bits are;
- every ATPG result passes check_result (re-simulated without faultsim);
- on small circuits, every UNDETECTABLE verdict is confirmed by trying all
  2^n input vectors, and every DETECTED verdict has some test.
"""

import random
from pathlib import Path

import pytest

from fatag.atpg import RANDOM_PATTERNS, run_atpg
from fatag.dalg import DAlgState
from fatag.faults import build_fault_list, evaluated_fault_list, fault_label
from fatag.model import Config, FaultStatus, Vector
from fatag.parser import parse_bench, read_bench
from fatag.sim2 import simulate
from fatag.verify import (
    check_redundancy,
    check_result,
    detecting_vectors,
    detects,
    exhaustive_detectable,
    po_words,
)
from tests import c17_golden as g
from tests.test_faultsim import C17_DETECTION
from tests.test_search import REDUNDANT

BENCHMARKS = Path(__file__).parent.parent / "benchmarks"
ALL_C17 = [Vector(format(i, "05b")) for i in range(32)]

# y = a OR (a AND b) is just a, so the AND output stuck-at-0 has no test.
ABSORPTION = """\
INPUT(a)
INPUT(b)
OUTPUT(y)
t = AND(a, b)
y = OR(a, t)
"""


def config(**kw):
    kw.setdefault("netlist", Path("x.bench"))
    return Config(**kw)


@pytest.fixture
def c17():
    return parse_bench(g.C17_BENCH, "c17")


@pytest.fixture(scope="module")
def c432():
    return read_bench(BENCHMARKS / "c432.bench")


def named(circuit, label):
    return next(
        f for f in build_fault_list(circuit).faults if fault_label(f, circuit) == label
    )


# ---------------------------------------------------------------------------
# The reference simulator itself
# ---------------------------------------------------------------------------


def test_fault_free_matches_the_c17_truth_table(c17):
    for v in ALL_C17:
        outs = po_words(c17, [int(b) for b in v.bits], 1)
        assert "".join(map(str, outs)) == g.TRUTH_TABLE[v.bits]
    assert simulate(c17, ALL_C17) == [g.TRUTH_TABLE[v.bits] for v in ALL_C17]


def test_c17_detection_counts_match_the_golden_table(c17):
    for f in evaluated_fault_list(c17, "equiv").faults:
        hits = detecting_vectors(c17, f, ALL_C17)
        count, first = C17_DETECTION[fault_label(f, c17)]
        assert (len(hits), ALL_C17[hits[0]].bits) == (count, first)


def test_exhaustive_finds_the_first_test_in_binary_order(c17):
    for f in evaluated_fault_list(c17, "equiv").faults:
        _count, first = C17_DETECTION[fault_label(f, c17)]
        assert exhaustive_detectable(c17, f) == Vector(first)


@pytest.mark.parametrize(
    ("text", "label"), [(REDUNDANT, "y SA0"), (ABSORPTION, "t SA0")]
)
def test_exhaustive_proves_known_redundancies(text, label):
    c = parse_bench(text)
    assert exhaustive_detectable(c, named(c, label)) is None


def test_exhaustive_refuses_big_circuits(c432):
    with pytest.raises(ValueError):
        exhaustive_detectable(c432, build_fault_list(c432).faults[0])


# ---------------------------------------------------------------------------
# Every generated vector really detects its fault
# ---------------------------------------------------------------------------


def fills(cube: Vector, rng: random.Random) -> list[Vector]:
    """The cube with X -> 0, X -> 1 and X -> random, three times."""
    out = [Vector(cube.bits.replace("X", "0")), Vector(cube.bits.replace("X", "1"))]
    for _ in range(3):
        out.append(
            Vector("".join(rng.choice("01") if c == "X" else c for c in cube.bits))
        )
    return out


@pytest.mark.parametrize("name", ["c17", "c432"])
def test_every_dalg_cube_detects_its_fault_whatever_the_x_bits(name, c17, c432):
    circuit = c17 if name == "c17" else c432
    rng = random.Random(1)
    checked = 0
    for fault in evaluated_fault_list(circuit, "equiv").faults:
        state = DAlgState(circuit, fault)
        if state.search(backtrack_limit=100) is not FaultStatus.DETECTED:
            continue
        for vector in fills(state.test_cube(), rng):
            assert detects(circuit, fault, vector), (
                fault_label(fault, circuit),
                vector,
            )
        checked += 1
    assert checked > 0


@pytest.mark.parametrize("fill", ["random", "zero"])
@pytest.mark.parametrize("patterns", [0, RANDOM_PATTERNS])
def test_atpg_result_passes_independent_check(c432, fill, patterns):
    result = run_atpg(config(fill=fill), c432, [], random_patterns=patterns)
    assert check_result(result) == []


def test_atpg_no_drop_detection_table_is_right(c17):
    result = run_atpg(config(drop=False), c17, [])
    assert check_result(result) == []
    assert max(len(h) for h in result.detected_by.values()) > 1  # all vectors


def test_check_result_catches_a_wrong_verdict(c17):
    result = run_atpg(config(), c17, [])
    victim = result.evaluated.faults[0].id
    result.status[victim] = FaultStatus.UNDETECTABLE  # plant a false proof
    problems = check_result(result)
    assert len(problems) == 1
    assert "UNDETECTABLE but vector" in problems[0]


def test_check_result_catches_a_wrong_table_entry(c17):
    result = run_atpg(config(), c17, [])
    fault = result.evaluated.faults[0]
    bad = [
        k
        for k in range(len(result.vectors))
        if not detects(c17, fault, result.vectors[k])
    ]
    result.detected_by[fault.id] = bad[:1]
    assert any("does not detect it" in p for p in check_result(result))


# ---------------------------------------------------------------------------
# Brute-force check of redundancy proofs on small circuits
# ---------------------------------------------------------------------------

GATES = ["AND", "NAND", "OR", "NOR", "XOR", "XNOR", "NOT", "BUFF"]


def random_netlist(
    rng: random.Random, n_pis: int, n_gates: int, xor_inputs: int = 2
) -> str:
    """A random combinational circuit; reconvergent fanout makes redundancy.

    XOR/XNOR get at most xor_inputs inputs (see the known-bug test below).
    """
    nets = [f"i{k}" for k in range(n_pis)]
    used: set[str] = set()
    lines = [f"INPUT({n})" for n in nets]
    body = []
    for k in range(n_gates):
        gtype = rng.choice(GATES)
        width = 1 if gtype in ("NOT", "BUFF") else rng.choice([2, 2, 3])
        if gtype in ("XOR", "XNOR"):
            width = min(width, xor_inputs)
        ins = rng.sample(nets, min(width, len(nets)))
        if gtype not in ("NOT", "BUFF") and len(ins) < 2:
            gtype = "BUFF"
            ins = ins[:1]
        used.update(ins)
        out = f"g{k}"
        body.append(f"{out} = {gtype}({', '.join(ins)})")
        nets.append(out)
    outputs = [n for n in nets if n not in used] or [nets[-1]]
    lines += [f"OUTPUT({n})" for n in outputs] + body
    return "\n".join(lines) + "\n"


@pytest.mark.parametrize("collapse", ["equiv", "none"])
def test_redundancy_proofs_on_random_small_circuits(collapse):
    rng = random.Random(2026)
    redundant_seen = 0
    for _ in range(40):
        circuit = parse_bench(
            random_netlist(rng, rng.randint(3, 6), rng.randint(6, 14))
        )
        result = run_atpg(
            config(collapse=collapse, backtrack_limit=10_000), circuit, []
        )
        assert result.count(FaultStatus.ABORTED) == 0  # small: always decided
        assert check_result(result) == []
        assert check_redundancy(result) == []
        redundant_seen += result.count(FaultStatus.UNDETECTABLE)
    assert redundant_seen > 0  # the circuits really did contain redundancies


@pytest.mark.parametrize("text", [REDUNDANT, ABSORPTION, g.C17_BENCH])
def test_redundancy_proofs_on_hand_made_circuits(text):
    result = run_atpg(config(collapse="none"), parse_bench(text), [])
    assert check_redundancy(result) == []
    assert check_result(result) == []


# Smallest circuit found where the D-algorithm calls a detectable fault
# UNDETECTABLE: i3 SA0 is detected by 0001 (any vector with i3 = 1 and
# i1 XNOR i2 = 1 works). Cause: DAlgState.drive_choices only tries "all side
# inputs 0" and "all side inputs 1" for XOR/XNOR, which is enough for
# 2-input gates but misses mixed values (01, 10) on a 3-input XOR. When
# dalg.py is fixed this test starts passing: then delete the xfail marker.
XOR3_BUG = """\
INPUT(i0)
INPUT(i1)
INPUT(i2)
INPUT(i3)
OUTPUT(i0)
OUTPUT(g2)
g0 = XNOR(i3, i1, i2)
g1 = XNOR(g0, i3)
g2 = NAND(g1, g0)
"""


def test_exhaustive_has_a_test_for_the_xor3_fault():
    c = parse_bench(XOR3_BUG)
    assert exhaustive_detectable(c, named(c, "i3 SA0")) is not None


@pytest.mark.xfail(
    strict=True, reason="D-algorithm D-drive misses mixed side values on 3-input XOR"
)
def test_dalg_on_three_input_xor():
    c = parse_bench(XOR3_BUG)
    state = DAlgState(c, named(c, "i3 SA0"))
    assert state.search(backtrack_limit=10_000) is FaultStatus.DETECTED
