"""Reverse-order compaction: fewer vectors, same detected faults."""

from pathlib import Path

from fatag.atpg import compact_reverse, run_atpg
from fatag.faults import evaluated_fault_list
from fatag.faultsim import detected_ids, fault_simulate
from fatag.model import Config, FaultStatus, Vector
from tests.test_dalg_state import c17  # noqa: F401


def test_duplicate_vector_is_dropped(c17):
    faults = evaluated_fault_list(c17, "equiv")
    v = Vector("10101")
    assert compact_reverse(c17, faults, [v, v]) == [v]


def test_fewer_vectors_same_coverage(c17):
    """00011 adds nothing that the vectors after it do not already detect."""
    faults = evaluated_fault_list(c17, "equiv")
    vectors = [Vector("00000"), Vector("00011"), Vector("11100"), Vector("01110"), Vector("10011")]
    before = detected_ids(fault_simulate(c17, faults, vectors))
    kept = compact_reverse(c17, faults, vectors)
    after = detected_ids(fault_simulate(c17, faults, kept))
    assert after == before  # coverage unchanged
    assert len(kept) < len(vectors)
    assert Vector("00011") not in kept
    # kept vectors are a subsequence of the originals, in the same order
    it = iter(vectors)
    assert all(any(v == w for w in it) for v in kept)


def test_atpg_records_patterns_before_and_after(c17):
    r = run_atpg(Config(netlist=Path("c17.bench"), fill="random", seed=1), c17, [])
    assert r.patterns_before_compaction == 7
    assert len(r.vectors) == 5
    assert r.count(FaultStatus.DETECTED) == 22
    # the detection table refers to the final, compacted vectors (§8.3)
    assert set(r.detected_by) == set(r.status)
    assert all(0 <= i < len(r.vectors) for hits in r.detected_by.values() for i in hits)
