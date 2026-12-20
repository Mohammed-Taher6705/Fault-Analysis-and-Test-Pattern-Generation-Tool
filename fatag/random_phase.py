"""Random-pattern phase before deterministic ATPG (checklist Step 3).

Random vectors are generated in seeded blocks (64 at a time) and fault-
simulated with dropping against the faults still open. Easy faults fall
out in the first few blocks; after that each block finds fewer and fewer
new faults. The phase stops as soon as one block's gain, the new faults it
detects as a share of the whole fault list, drops below min_gain (1%),
because from there on the D-algorithm is the cheaper way to find tests.

Only the vectors that detect a new fault are kept (every other vector in
the block adds nothing), so the phase hands far fewer patterns to
compaction. All randomness comes from the rng passed in (seeded with
--seed), so the same seed always gives the same vectors.
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass, field

from fatag.faultsim import ConeCache, fault_simulate
from fatag.model import Circuit, FaultList, Vector

BLOCK = 64  # vectors per block: one machine word of patterns
MIN_GAIN = 0.01  # stop when a block detects < 1% of the fault list


@dataclass(slots=True)
class BlockStat:
    """One row of the coverage-vs-patterns curve (report §7 graph)."""

    vectors_tried: int  # random vectors simulated so far, this block included
    new_detected: int  # faults this block detected for the first time
    total_detected: int  # faults detected by the phase so far
    gain: float  # new_detected / size of the fault list


@dataclass(slots=True)
class RandomPhaseResult:
    vectors: list[Vector]  # kept vectors: each one detects some new fault
    detected: set[int]  # fault ids detected by the phase
    tried: int  # random vectors simulated in total
    blocks: list[BlockStat] = field(default_factory=list)
    stop_reason: str = ""  # "low gain", "all detected", "max vectors", "time"


def random_vector(width: int, rng: random.Random) -> Vector:
    return Vector("".join(rng.choice("01") for _ in range(width)))


def random_phase(
    circuit: Circuit,
    faults: FaultList,
    rng: random.Random,
    max_vectors: int = 4096,
    block: int = BLOCK,
    min_gain: float = MIN_GAIN,
    deadline: float = math.inf,
    cones: ConeCache | None = None,
) -> RandomPhaseResult:
    """Simulate random blocks until the gain drops below min_gain.

    faults: the faults still open (already-detected ones left out).
    max_vectors: hard cap on random vectors tried; 0 skips the phase.
    deadline: time.process_time() value at which to stop (--time-limit).
    The gain is measured against len(faults), the list given in.
    """
    if block < 1:
        raise ValueError("block must be at least 1")
    result = RandomPhaseResult(vectors=[], detected=set(), tried=0)
    total = len(faults.faults)
    remaining = list(faults.faults)
    width = len(circuit.pis)
    if max_vectors <= 0 or total == 0:
        result.stop_reason = "max vectors" if total else "all detected"
        return result

    while True:
        if not remaining:
            result.stop_reason = "all detected"
            break
        if result.tried >= max_vectors:
            result.stop_reason = "max vectors"
            break
        if time.process_time() > deadline:
            result.stop_reason = "time"
            break

        size = min(block, max_vectors - result.tried)
        vectors = [random_vector(width, rng) for _ in range(size)]
        hits = fault_simulate(
            circuit,
            FaultList(remaining, faults.collapsed),
            vectors,
            drop=True,
            block=block,
            cones=cones,
        )
        new = {fid for fid, found in hits.items() if found}
        useful = sorted({found[0] for found in hits.values() if found})
        result.vectors.extend(vectors[i] for i in useful)
        result.detected |= new
        result.tried += size
        remaining = [f for f in remaining if f.id not in new]

        gain = len(new) / total
        result.blocks.append(
            BlockStat(result.tried, len(new), len(result.detected), gain)
        )
        if gain < min_gain:
            result.stop_reason = "low gain"
            break
    return result
