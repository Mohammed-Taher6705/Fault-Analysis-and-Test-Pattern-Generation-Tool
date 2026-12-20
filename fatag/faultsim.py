"""Parallel-pattern single-fault fault simulation (spec §7 FR4).

Patterns are packed into Python ints exactly as in sim2: bit k of a word is
the value under pattern k of the current block. For every block the good
circuit is simulated once; then each fault is injected on its own and only
the gates in its fan-out cone are re-evaluated. A fault is detected by
pattern k when bit k differs between the good and the faulty value at a PO.

Where a fault acts depends on its line (§4.2):
- STEM on net n: net n takes the stuck value everywhere, including its own
  PO if n is a PO. The cone starts at every gate n drives.
- BRANCH (gate g, pin p): only pin p of gate g sees the stuck value. The
  cone starts at g.
- PO_BRANCH on net n: only what the PO observes changes. No gates.

Fault dropping: once a vector detects a fault, the fault is removed from
the list for every later block, which is where most of the speed-up on big
circuits comes from. --no-drop keeps every fault to the end so that every
detecting vector is recorded.
"""

from __future__ import annotations

import time

from fatag.faults import build_fault_list, evaluated_fault_list
from fatag.model import (
    Circuit,
    Config,
    Fault,
    FaultList,
    FaultStatus,
    LineKind,
    Result,
    Vector,
)
from fatag.sim2 import eval_gate, pack, simulate_words
from fatag.vectors import fill_vectors


class ConeCache:
    """Fan-out cones in topological order, computed once per start gate set.

    Building cones is the expensive part of fault simulation, and ATPG calls
    fault_simulate hundreds of times on the same circuit, so the cache is
    kept between calls: ConeCache.for_circuit(circuit) hands back the same
    cache for the same Circuit object (it remembers the last few circuits).
    """

    _recent: list[tuple[Circuit, ConeCache]] = []  # newest last
    _KEEP = 4

    def __init__(self, circuit: Circuit) -> None:
        self.circuit = circuit
        # gate id -> position in topo_order, used to sort a cone
        self.position = {g: i for i, g in enumerate(circuit.topo_order)}
        self._cache: dict[tuple[int, ...], list[int]] = {}

    @classmethod
    def for_circuit(cls, circuit: Circuit) -> ConeCache:
        """The shared cache for this exact Circuit object (built on first use)."""
        for i, (known, cache) in enumerate(cls._recent):
            if known is circuit:
                cls._recent.append(cls._recent.pop(i))  # mark as most recent
                return cache
        cache = cls(circuit)
        cls._recent.append((circuit, cache))
        del cls._recent[: -cls._KEEP]
        return cache

    def cone(self, start_gates: list[int]) -> list[int]:
        """Every gate reachable from start_gates (included), in topo order."""
        key = tuple(sorted(set(start_gates)))
        if key not in self._cache:
            nets, gates = self.circuit.nets, self.circuit.gates
            seen = set(key)
            stack = list(key)
            while stack:
                gate_id = stack.pop()
                for sink_gate, _pin in nets[gates[gate_id].output].sinks:
                    if sink_gate not in seen:
                        seen.add(sink_gate)
                        stack.append(sink_gate)
            self._cache[key] = sorted(seen, key=self.position.__getitem__)
        return self._cache[key]


def fanout_cone(circuit: Circuit, start_gates: list[int]) -> list[int]:
    """Gates reachable from start_gates, in topological order (no caching)."""
    return ConeCache(circuit).cone(start_gates)


def detect_word(
    circuit: Circuit, fault: Fault, good: list[int], mask: int, cones: ConeCache
) -> int:
    """Bit k is 1 if pattern k of this block detects the fault.

    good: bit-parallel good value of every net (from simulate_words).
    mask: one 1-bit per pattern in the block.
    """
    line = circuit.lines[fault.line]
    net = line.net
    stuck = mask if fault.stuck_at else 0

    # Not activated by any pattern in the block: the line already has the
    # stuck value everywhere, so the faulty circuit equals the good one.
    if good[net] == stuck:
        return 0

    if line.kind is LineKind.PO_BRANCH:
        return good[net] ^ stuck

    if line.kind is LineKind.STEM:
        faulty = {net: stuck}  # nets whose faulty value differs from good
        start = [gate_id for gate_id, _pin in circuit.nets[net].sinks]
        forced_pin = None
    else:  # BRANCH
        faulty = {}
        start = [line.sink[0]]
        forced_pin = line.sink  # (gate id, pin) that sees the stuck value

    for gate_id in cones.cone(start):
        gate = circuit.gates[gate_id]
        inputs = []
        changed = False
        for pin, in_net in enumerate(gate.inputs):
            if forced_pin == (gate_id, pin):
                inputs.append(stuck)
                changed = True
            elif in_net in faulty:
                inputs.append(faulty[in_net])
                changed = True
            else:
                inputs.append(good[in_net])
        if not changed:
            continue  # same inputs as the good circuit, so same output
        value = eval_gate(gate.type, inputs, mask)
        if value != good[gate.output]:
            faulty[gate.output] = value

    detected = 0
    for f_net, value in faulty.items():
        if circuit.nets[f_net].is_po:
            detected |= value ^ good[f_net]
    return detected


def set_bits(word: int, base: int) -> list[int]:
    """Indices base + k of the 1-bits of word, lowest first."""
    found = []
    while word:
        low = word & -word  # isolate the lowest 1-bit
        found.append(base + low.bit_length() - 1)
        word ^= low
    return found


def fault_simulate(
    circuit: Circuit,
    fault_list: FaultList,
    vectors: list[Vector],
    drop: bool = True,
    block: int = 64,
    cones: ConeCache | None = None,
) -> dict[int, list[int]]:
    """Fault id -> indices (0-based) of the vectors that detect it.

    drop=True (default, fault dropping): a fault is simulated only until
    the first vector detects it, and its list holds just that one index.
    drop=False (--no-drop): every fault is simulated against every vector,
    and its list holds every detecting index, as the full detection table
    needs (§8.2).

    Vectors must be complete (0/1 only); X-fill happens before this call.
    Every fault in the list gets an entry; [] means not detected.
    cones: leave it out to reuse the circuit's shared cache (see ConeCache).
    """
    if block < 1:
        raise ValueError("block must be at least 1")
    if cones is None:
        cones = ConeCache.for_circuit(circuit)
    detections: dict[int, list[int]] = {f.id: [] for f in fault_list.faults}
    alive = list(fault_list.faults)  # faults still simulated
    for base in range(0, len(vectors), block):
        if not alive:
            break  # every fault dropped: the remaining vectors add nothing
        chunk = vectors[base : base + block]
        mask = (1 << len(chunk)) - 1
        good = simulate_words(circuit, pack(chunk, len(circuit.pis)), mask)
        still_alive = []
        for fault in alive:
            word = detect_word(circuit, fault, good, mask, cones)
            if word and drop:
                lowest = word & -word  # first detecting vector in the block
                detections[fault.id].append(base + lowest.bit_length() - 1)
                continue  # dropped: not simulated in later blocks
            if word:
                detections[fault.id].extend(set_bits(word, base))
            still_alive.append(fault)
        alive = still_alive
    return detections


def detected_ids(detections: dict[int, list[int]]) -> set[int]:
    """Ids of the faults that at least one vector detects."""
    return {fault_id for fault_id, hits in detections.items() if hits}


def run_fault_simulation(
    config: Config, circuit: Circuit, vectors: list[Vector]
) -> Result:
    """--mode faultsim: X-fill the user's vectors, fault-simulate, fill a Result.

    Detected faults get FaultStatus.DETECTED; the rest stay UNTESTED, because
    fault simulation alone cannot prove a fault undetectable.
    cpu_time covers the fill and the simulation (time.process_time, §9.3).
    """
    start = time.process_time()
    evaluated = evaluated_fault_list(circuit, config.collapse)
    filled = fill_vectors(vectors, config.fill, config.seed)
    detections = fault_simulate(circuit, evaluated, filled, drop=config.drop)
    result = Result(
        config=config,
        circuit=circuit,
        uncollapsed=build_fault_list(circuit),
        evaluated=evaluated,
        algorithm="fault simulation",
        vectors=filled,
        patterns_before_compaction=len(filled),
    )
    for fault in evaluated.faults:
        hits = detections[fault.id]
        result.status[fault.id] = FaultStatus.DETECTED if hits else FaultStatus.UNTESTED
        if hits:
            result.detected_by[fault.id] = hits
    result.cpu_time = time.process_time() - start
    return result
