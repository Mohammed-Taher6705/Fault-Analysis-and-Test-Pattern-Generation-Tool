"""ATPG driver (spec §7): the D-algorithm on every fault, with fault dropping.

For each fault of the evaluated list that is still untested:
  1. run the D-algorithm (fatag.dalg) with the per-fault backtrack limit;
  2. DETECTED: fill the test cube's X bits and fault-simulate the vector
     against every fault still open, so the faults it also catches are
     dropped and never searched;
  3. UNDETECTABLE (search exhausted) or ABORTED (limit hit): record it.
--time-limit is one CPU budget (time.process_time, user + system, §9.3)
for the whole run; once it is spent, every fault not yet decided is ABORTED.
Vectors given with --vectors are simulated first, as seed patterns (§5.2).
Every fault ends up DETECTED, UNDETECTABLE or ABORTED (§8.3: D + U + A = T).
"""

from __future__ import annotations

import time

from fatag.dalg import DAlgState
from fatag.faults import build_fault_list, evaluated_fault_list
from fatag.faultsim import fault_simulate
from fatag.model import Circuit, Config, FaultList, FaultStatus, Result, Vector
from fatag.vectors import fill_vectors

OPEN = (FaultStatus.UNTESTED, FaultStatus.ABORTED)  # a new vector may still detect these


def run_atpg(config: Config, circuit: Circuit, seed_vectors: list[Vector]) -> Result:
    start = time.process_time()
    evaluated = evaluated_fault_list(circuit, config.collapse)
    status = {f.id: FaultStatus.UNTESTED for f in evaluated.faults}
    vectors: list[Vector] = []

    def add(new: list[Vector]) -> None:
        """Keep the new vectors and mark every open fault they detect."""
        open_faults = [f for f in evaluated.faults if status[f.id] in OPEN]
        hits = fault_simulate(circuit, FaultList(open_faults, evaluated.collapsed), new)
        for fault_id, found in hits.items():
            if found:
                status[fault_id] = FaultStatus.DETECTED
        vectors.extend(new)

    if seed_vectors:
        add(fill_vectors(seed_vectors, config.fill, config.seed))

    deadline = start + config.time_limit  # one CPU budget for the whole run
    for fault in evaluated.faults:
        if status[fault.id] is not FaultStatus.UNTESTED:
            continue  # dropped: an earlier vector already detects it
        if time.process_time() > deadline:
            status[fault.id] = FaultStatus.ABORTED  # budget spent: not searched
            continue
        state = DAlgState(circuit, fault)
        outcome = state.search(config.backtrack_limit, deadline)
        if outcome is FaultStatus.DETECTED:
            add(fill_vectors([state.test_cube()], "zero", 0))  # step 8: --fill
            if status[fault.id] is not FaultStatus.DETECTED:
                raise AssertionError(f"D-algorithm cube misses fault {fault.id}")
        else:
            status[fault.id] = outcome

    result = Result(
        config=config,
        circuit=circuit,
        uncollapsed=build_fault_list(circuit),
        evaluated=evaluated,
        status=status,
        vectors=vectors,
        patterns_before_compaction=len(vectors),
    )
    # Detection table (§8.2): first detecting vector, or all with --no-drop.
    detections = fault_simulate(circuit, evaluated, vectors, drop=config.drop)
    result.detected_by = {fid: found for fid, found in detections.items() if found}
    result.cpu_time = time.process_time() - start
    return result
