"""ATPG driver (spec §7): the D-algorithm on every fault, with fault dropping.

For each fault of the evaluated list that is still untested:
  1. run the D-algorithm (fatag.dalg) with the per-fault backtrack limit;
  2. DETECTED: fill the test cube's X bits and fault-simulate the vector
     against every fault still open, so the faults it also catches are
     dropped and never searched;
  3. UNDETECTABLE (search exhausted) or ABORTED (limit hit): record it.
  Optionally a random-pattern phase runs first, then a random tail with no
  gain rule. At the end, reverse-order compaction removes vectors that add
  nothing.
--time-limit is one CPU budget (time.process_time, user + system, §9.3)
for the whole run; once it is spent, every fault not yet decided is ABORTED.
Vectors given with --vectors are simulated first, as seed patterns (§5.2).
Every fault ends up DETECTED, UNDETECTABLE or ABORTED (§8.3: D + U + A = T).
"""

from __future__ import annotations

import random
import time

from fatag.dalg import DAlgState
from fatag.faults import build_fault_list, evaluated_fault_list
from fatag.faultsim import ConeCache, fault_simulate
from fatag.model import Circuit, Config, FaultList, FaultStatus, Result, Vector
from fatag.random_phase import random_phase
from fatag.vectors import fill_vectors

# A new vector may still detect these.
OPEN = (FaultStatus.UNTESTED, FaultStatus.ABORTED)
RANDOM_PATTERNS = 4096  # cap on the random phase; it stops earlier at < 1% gain
TAIL_PATTERNS = 16384  # random tail: no gain rule, catches random-easy leftovers


def fill_cube(cube: Vector, fill: str, rng: random.Random) -> Vector:
    """X-fill one test cube (--fill, §5.3): X -> 0, or X -> a random bit.

    The X bits are free: the D-algorithm proved the target fault is detected
    whatever they are. Random bits make the vector likely to detect other
    faults too, so more faults are dropped and fewer searches are needed.
    One rng for the whole run (seeded with --seed) keeps runs repeatable.
    """
    if fill == "zero":
        return Vector(cube.bits.replace("X", "0"))
    if fill == "random":
        return Vector(
            "".join(rng.choice("01") if ch == "X" else ch for ch in cube.bits)
        )
    raise ValueError(f"unknown fill mode {fill!r}")


def compact_reverse(
    circuit: Circuit, faults: FaultList, vectors: list[Vector]
) -> list[Vector]:
    """Reverse-order compaction: drop vectors that add no detected fault.

    Fault-simulate the vectors last to first, with fault dropping. A vector
    is kept only if it is the first (in that order) to detect some fault.
    Late vectors were generated for the hard faults, and they usually catch
    many easy faults too, so the early vectors made for those easy faults
    become redundant. Every fault detected before is still detected after.
    Kept vectors stay in their original order.
    """
    backwards = vectors[::-1]
    hits = fault_simulate(circuit, faults, backwards, drop=True)
    needed = {found[0] for found in hits.values() if found}
    return [v for i, v in enumerate(backwards) if i in needed][::-1]


def run_atpg(
    config: Config,
    circuit: Circuit,
    seed_vectors: list[Vector],
    random_patterns: int = 0,
) -> Result:
    """Classify every fault; see the module docstring.

    random_patterns > 0 first runs the random phase (fatag.random_phase):
    seeded blocks of 64 random vectors, at most random_patterns of them,
    stopping once a block detects < 1% of the faults. They catch most easy
    faults for almost nothing, so the D-algorithm only searches for the
    hard ones. Only random vectors that detect a new fault are kept.
    """
    start = time.process_time()
    evaluated = evaluated_fault_list(circuit, config.collapse)
    status = {f.id: FaultStatus.UNTESTED for f in evaluated.faults}
    vectors: list[Vector] = []
    rng = random.Random(config.seed)  # random phase and X-fill of cubes
    cones = ConeCache.for_circuit(circuit)  # one cone cache for the whole run
    deadline = start + config.time_limit  # one CPU budget for the whole run

    def add(new: list[Vector]) -> None:
        """Keep the new vectors and mark every open fault they detect."""
        open_faults = [f for f in evaluated.faults if status[f.id] in OPEN]
        hits = fault_simulate(
            circuit, FaultList(open_faults, evaluated.collapsed), new, cones=cones
        )
        for fault_id, found in hits.items():
            if found:
                status[fault_id] = FaultStatus.DETECTED
        vectors.extend(new)

    if seed_vectors:
        add(fill_vectors(seed_vectors, config.fill, config.seed))
    if random_patterns:
        open_faults = [f for f in evaluated.faults if status[f.id] in OPEN]
        phase = random_phase(
            circuit,
            FaultList(open_faults, evaluated.collapsed),
            rng,
            max_vectors=random_patterns,
            deadline=deadline,
            cones=cones,
        )
        for fault_id in phase.detected:
            status[fault_id] = FaultStatus.DETECTED
        vectors.extend(phase.vectors)
        # Random tail: the 1% rule stops while many faults left are still easy
        # for random vectors but very hard for the D-algorithm (XOR-heavy
        # c499/c1908 abort after 1000 backtracks each). Random vectors with no
        # gain rule catch them in well under a second; only useful ones are kept.
        open_faults = [f for f in evaluated.faults if status[f.id] in OPEN]
        tail = random_phase(
            circuit,
            FaultList(open_faults, evaluated.collapsed),
            rng,
            max_vectors=TAIL_PATTERNS,
            min_gain=0.0,
            deadline=deadline,
            cones=cones,
        )
        for fault_id in tail.detected:
            status[fault_id] = FaultStatus.DETECTED
        vectors.extend(tail.vectors)
    for fault in evaluated.faults:
        if status[fault.id] is not FaultStatus.UNTESTED:
            continue  # dropped: an earlier vector already detects it
        if time.process_time() > deadline:
            status[fault.id] = FaultStatus.ABORTED  # budget spent: not searched
            continue
        state = DAlgState(circuit, fault)
        outcome = state.search(config.backtrack_limit, deadline)
        if outcome is FaultStatus.DETECTED:
            add([fill_cube(state.test_cube(), config.fill, rng)])
            if status[fault.id] is not FaultStatus.DETECTED:
                raise AssertionError(f"D-algorithm cube misses fault {fault.id}")
        else:
            status[fault.id] = outcome

    detected = [f for f in evaluated.faults if status[f.id] is FaultStatus.DETECTED]
    final = compact_reverse(circuit, FaultList(detected, evaluated.collapsed), vectors)
    result = Result(
        config=config,
        circuit=circuit,
        uncollapsed=build_fault_list(circuit),
        evaluated=evaluated,
        status=status,
        vectors=final,
        patterns_before_compaction=len(vectors),
    )
    # Detection table (§8.2) on the final vectors: first detecting vector,
    # or all of them with --no-drop.
    detections = fault_simulate(circuit, evaluated, final, drop=config.drop)
    result.detected_by = {fid: found for fid, found in detections.items() if found}
    result.cpu_time = time.process_time() - start
    return result
