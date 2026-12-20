"""Tests for the random-pattern phase (fatag/random_phase.py)."""

import random
from pathlib import Path

import pytest

from fatag.atpg import run_atpg
from fatag.faults import evaluated_fault_list
from fatag.faultsim import ConeCache, detected_ids, fault_simulate
from fatag.model import Config, FaultList, FaultStatus
from fatag.parser import parse_bench, read_bench
from fatag.random_phase import random_phase
from tests.c17_golden import C17_BENCH

BENCHMARKS = Path(__file__).parent.parent / "benchmarks"


@pytest.fixture
def c17():
    return parse_bench(C17_BENCH, "c17")


@pytest.fixture(scope="module")
def c432():
    return read_bench(BENCHMARKS / "c432.bench")


def test_c17_all_detected_then_stops(c17):
    faults = evaluated_fault_list(c17, "equiv")
    r = random_phase(c17, faults, random.Random(1))
    assert r.detected == {f.id for f in faults.faults}
    assert r.stop_reason == "all detected"
    assert r.tried == 64  # one block is enough for c17


def test_kept_vectors_detect_what_the_phase_claims(c432):
    faults = evaluated_fault_list(c432, "equiv")
    r = random_phase(c432, faults, random.Random(1))
    assert detected_ids(fault_simulate(c432, faults, r.vectors)) == r.detected


def test_every_kept_vector_is_needed(c432):
    """Each kept vector was the first to detect some fault."""
    faults = evaluated_fault_list(c432, "equiv")
    r = random_phase(c432, faults, random.Random(1))
    firsts = {h[0] for h in fault_simulate(c432, faults, r.vectors).values() if h}
    assert firsts == set(range(len(r.vectors)))
    assert len(r.vectors) < r.tried


def test_stops_when_gain_drops_below_one_percent(c432):
    faults = evaluated_fault_list(c432, "equiv")
    r = random_phase(c432, faults, random.Random(1))
    assert r.stop_reason == "low gain"
    assert r.blocks[-1].gain < 0.01
    assert all(b.gain >= 0.01 for b in r.blocks[:-1])  # earlier blocks kept going
    assert r.blocks[-1].total_detected == len(r.detected)


def test_min_gain_zero_runs_to_the_cap(c432):
    faults = evaluated_fault_list(c432, "equiv")
    r = random_phase(c432, faults, random.Random(1), max_vectors=200, min_gain=0)
    assert r.tried == 200  # 64 + 64 + 64 + 8: last block is cut to the cap
    assert r.stop_reason in ("max vectors", "all detected")


def test_same_seed_same_vectors(c432):
    faults = evaluated_fault_list(c432, "equiv")
    a = random_phase(c432, faults, random.Random(5))
    b = random_phase(c432, faults, random.Random(5))
    c = random_phase(c432, faults, random.Random(6))
    assert a.vectors == b.vectors
    assert a.vectors != c.vectors


def test_zero_max_vectors_skips_the_phase(c17):
    faults = evaluated_fault_list(c17, "equiv")
    r = random_phase(c17, faults, random.Random(1), max_vectors=0)
    assert (r.vectors, r.detected, r.tried) == ([], set(), 0)


def test_empty_fault_list(c17):
    r = random_phase(c17, FaultList([], True), random.Random(1))
    assert r.stop_reason == "all detected"
    assert r.vectors == []


def test_deadline_in_the_past_stops_at_once(c432):
    faults = evaluated_fault_list(c432, "equiv")
    r = random_phase(c432, faults, random.Random(1), deadline=0.0)
    assert (r.tried, r.stop_reason) == (0, "time")


def test_atpg_with_random_phase_still_classifies_everything(c432):
    config = Config(netlist=Path("c432.bench"))
    r = run_atpg(config, c432, [], random_patterns=4096)
    total = len(r.status)
    assert total == 524
    detected = r.count(FaultStatus.DETECTED)
    undetectable = r.count(FaultStatus.UNDETECTABLE)
    aborted = r.count(FaultStatus.ABORTED)
    assert detected + undetectable + aborted == total  # §8.3
    # every fault called detected really is detected by the final vectors
    assert {fid for fid, s in r.status.items() if s is FaultStatus.DETECTED} == (
        detected_ids(fault_simulate(c432, r.evaluated, r.vectors))
    )


def test_cone_cache_is_shared_between_calls(c17):
    assert ConeCache.for_circuit(c17) is ConeCache.for_circuit(c17)
    other = parse_bench(C17_BENCH, "c17")  # same netlist, different object
    assert ConeCache.for_circuit(other) is not ConeCache.for_circuit(c17)
