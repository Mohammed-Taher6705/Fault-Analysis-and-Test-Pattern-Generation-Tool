"""ATPG driver: every fault classified, fault dropping, seed vectors."""

from pathlib import Path

from fatag.atpg import run_atpg
from fatag.dalg import DAlgState
from fatag.model import Config, FaultStatus, Vector
from fatag.parser import parse_bench
from tests.test_dalg_state import c17  # noqa: F401
from tests.test_search import REDUNDANT, TWO_PATHS

DETECTED, UNDETECTABLE, ABORTED = (
    FaultStatus.DETECTED,
    FaultStatus.UNDETECTABLE,
    FaultStatus.ABORTED,
)


def config(**kw):
    return Config(netlist=Path("x.bench"), **kw)


def test_c17_all_detected_with_dropping(c17):
    r = run_atpg(config(), c17, [])
    assert len(r.status) == 22
    assert r.count(DETECTED) == 22
    # fault dropping: far fewer vectors than faults
    assert len(r.vectors) < 22
    assert len(r.vectors) <= r.patterns_before_compaction  # compaction (step 9)
    assert all(v.is_complete and len(v.bits) == 5 for v in r.vectors)
    # every detected fault names a vector that exists (§8.3)
    assert set(r.detected_by) == set(r.status)
    assert all(0 <= i < len(r.vectors) for hits in r.detected_by.values() for i in hits)


def test_dropping_saves_searches(c17, monkeypatch):
    calls = []
    real = DAlgState.search

    def counting(self, *args):
        calls.append(self.fault.id)
        return real(self, *args)

    monkeypatch.setattr(DAlgState, "search", counting)
    r = run_atpg(config(), c17, [])
    assert len(calls) == r.patterns_before_compaction < 22  # one search per new vector


def test_redundant_circuit_classified():
    c = parse_bench(REDUNDANT, "redundant")
    r = run_atpg(config(), c, [])
    assert r.count(UNDETECTABLE) >= 1
    assert r.count(DETECTED) + r.count(UNDETECTABLE) + r.count(ABORTED) == len(r.status)


def test_backtrack_limit_zero_gives_aborted():
    c = parse_bench(TWO_PATHS, "two_paths")
    r = run_atpg(config(backtrack_limit=0, collapse="none"), c, [])
    assert r.count(ABORTED) >= 1
    assert r.count(DETECTED) + r.count(UNDETECTABLE) + r.count(ABORTED) == len(r.status)


def test_seed_vectors_are_used_first(c17, monkeypatch):
    """--vectors are simulated before any search, so they drop faults too.

    (Compaction may remove a seed vector later, so check the counts, not
    the final vector list.)
    """
    calls = []
    real = DAlgState.search

    def counting(self, *args):
        calls.append(self.fault.id)
        return real(self, *args)

    monkeypatch.setattr(DAlgState, "search", counting)
    seeds = [Vector("00000"), Vector("11111")]
    r = run_atpg(config(fill="zero"), c17, seeds)
    assert r.patterns_before_compaction == len(seeds) + len(calls)
    assert len(calls) < 9  # without seeds, zero fill needs 9 searches on c17
    assert r.count(DETECTED) == 22


def test_random_phase_drops_easy_faults(c17, monkeypatch):
    """64 random vectors already detect every c17 fault: no search needed."""
    calls = []
    real = DAlgState.search

    def counting(self, *args):
        calls.append(self.fault.id)
        return real(self, *args)

    monkeypatch.setattr(DAlgState, "search", counting)
    r = run_atpg(config(), c17, [], random_patterns=64)
    assert calls == []
    assert r.count(DETECTED) == 22
    # the random phase keeps only vectors that detect a new fault
    assert r.patterns_before_compaction < 64
    assert len(r.vectors) <= r.patterns_before_compaction
