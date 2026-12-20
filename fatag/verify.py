"""Independent checks of ATPG results (checklist Step 3).

These deliberately do NOT use fatag.faultsim: they re-simulate the whole
circuit with the fault injected, the slow and obvious way, so a bug in the
fast fault simulator or in the D-algorithm cannot hide behind itself.

- detects(): does one vector detect one fault?
- check_result(): every fault ATPG calls DETECTED really is detected by the
  final vectors, the detection table is right, and no fault called
  UNDETECTABLE is detected by any final vector.
- exhaustive_detectable(): try all 2^n input vectors (small circuits only)
  to prove a fault detectable or truly redundant. This is the ground truth
  for the D-algorithm's UNDETECTABLE verdicts.
"""

from __future__ import annotations

from fatag.model import Circuit, Fault, FaultStatus, LineKind, Result, Vector
from fatag.sim2 import eval_gate, pack

MAX_EXHAUSTIVE_PIS = 20  # 2^20 = about a million vectors: still a few seconds
CHUNK_BITS = 12  # exhaustive search simulates 4096 vectors per pass
DECIDED = (FaultStatus.DETECTED, FaultStatus.UNDETECTABLE, FaultStatus.ABORTED)


def po_words(
    circuit: Circuit, pi_words: list[int], mask: int, fault: Fault | None = None
) -> list[int]:
    """Bit-parallel PO values of the whole circuit, with one fault injected.

    Every gate is evaluated (no cones, no shortcuts). The fault is applied
    exactly as §4.2 defines it: a stem fault changes the net everywhere, a
    branch fault only one gate pin, a PO tap only what the PO sees.
    """
    line = circuit.lines[fault.line] if fault is not None else None
    stuck = (mask if fault.stuck_at else 0) if fault is not None else 0

    def stem_value(net: int, value: int) -> int:
        if line is not None and line.kind is LineKind.STEM and line.net == net:
            return stuck
        return value

    values = [0] * len(circuit.nets)
    for net, word in zip(circuit.pis, pi_words, strict=True):
        values[net] = stem_value(net, word)
    for gate_id in circuit.topo_order:
        gate = circuit.gates[gate_id]
        inputs = []
        for pin, net in enumerate(gate.inputs):
            if line is not None and line.kind is LineKind.BRANCH:
                if line.sink == (gate_id, pin):
                    inputs.append(stuck)
                    continue
            inputs.append(values[net])
        values[gate.output] = stem_value(
            gate.output, eval_gate(gate.type, inputs, mask)
        )
    outs = []
    for po in circuit.pos:
        if line is not None and line.kind is LineKind.PO_BRANCH and line.net == po:
            outs.append(stuck)
        else:
            outs.append(values[po])
    return outs


def detection_word(
    circuit: Circuit, fault: Fault, pi_words: list[int], mask: int
) -> int:
    """Bit k is 1 when pattern k gives a different PO value with the fault."""
    good = po_words(circuit, pi_words, mask)
    bad = po_words(circuit, pi_words, mask, fault)
    word = 0
    for g, b in zip(good, bad, strict=True):
        word |= g ^ b
    return word


def detects(circuit: Circuit, fault: Fault, vector: Vector) -> bool:
    """True if this one complete vector detects the fault."""
    return bool(detection_word(circuit, fault, pack([vector], len(circuit.pis)), 1))


def detecting_vectors(
    circuit: Circuit, fault: Fault, vectors: list[Vector]
) -> list[int]:
    """Indices of the vectors that detect the fault (all at once)."""
    if not vectors:
        return []
    mask = (1 << len(vectors)) - 1
    word = detection_word(circuit, fault, pack(vectors, len(circuit.pis)), mask)
    return [k for k in range(len(vectors)) if word >> k & 1]


def exhaustive_detectable(circuit: Circuit, fault: Fault) -> Vector | None:
    """A test for the fault found by trying every input vector, or None.

    None proves the fault redundant. Only for circuits with at most
    MAX_EXHAUSTIVE_PIS inputs. Vectors are tried in binary order
    (PI 0 is the leftmost bit), CHUNK_BITS low bits at a time in parallel.
    """
    n = len(circuit.pis)
    if n > MAX_EXHAUSTIVE_PIS:
        raise ValueError(f"{n} PIs is too many for exhaustive search")
    low = min(n, CHUNK_BITS)  # these PIs take every value inside one pass
    size = 1 << low
    mask = (1 << size) - 1
    # Word for PI i among the `low` rightmost PIs: bit k = bit of k.
    low_words = []
    for bit in range(low - 1, -1, -1):
        word = 0
        for k in range(size):
            if k >> bit & 1:
                word |= 1 << k
        low_words.append(word)
    high = n - low
    for prefix in range(1 << high):
        high_words = [mask if prefix >> (high - 1 - i) & 1 else 0 for i in range(high)]
        word = detection_word(circuit, fault, high_words + low_words, mask)
        if word:
            k = (word & -word).bit_length() - 1
            bits = format(prefix, f"0{high}b") if high else ""
            return Vector(bits + format(k, f"0{low}b"))
    return None


def check_result(result: Result) -> list[str]:
    """Every problem found in an ATPG/faultsim Result; [] means all good.

    Checks against the final vectors, re-simulated independently:
    1. every DETECTED fault is detected by at least one final vector;
    2. no UNDETECTABLE fault is detected by any final vector;
    3. detected_by names only real vector indices, and each named vector
       really detects that fault;
    4. every vector is complete and has one bit per PI;
    5. D + U + A covers the whole evaluated list (§8.3).
    """
    circuit, vectors = result.circuit, result.vectors
    problems = []
    n = len(circuit.pis)
    for i, v in enumerate(vectors):
        if not v.is_complete or len(v.bits) != n:
            problems.append(f"vector {i} '{v.bits}' is not {n} bits of 0/1")
    if problems:
        return problems

    for fault in result.evaluated.faults:
        status = result.status.get(fault.id)
        hits = detecting_vectors(circuit, fault, vectors)
        name = f"fault {fault.id}"
        if status is FaultStatus.DETECTED and not hits:
            problems.append(f"{name} is DETECTED but no final vector detects it")
        if status is FaultStatus.UNDETECTABLE and hits:
            problems.append(f"{name} is UNDETECTABLE but vector {hits[0]} detects it")
        for k in result.detected_by.get(fault.id, []):
            if not 0 <= k < len(vectors):
                problems.append(f"{name}: detection table names missing vector {k}")
            elif k not in hits:
                problems.append(f"{name}: vector {k} in the table does not detect it")

    counted = {fid for fid, s in result.status.items() if s in DECIDED}
    missing = {f.id for f in result.evaluated.faults} - counted
    if missing and result.algorithm != "fault simulation":
        problems.append(f"{len(missing)} faults are not detected/undetectable/aborted")
    return problems


def check_redundancy(result: Result) -> list[str]:
    """Brute-force check of every verdict ATPG proved (small circuits only).

    UNDETECTABLE must mean no input vector at all detects the fault, and
    DETECTED must mean some vector does. ABORTED faults are skipped: the
    D-algorithm gave no verdict, so there is nothing to check.
    """
    circuit = result.circuit
    problems = []
    for fault in result.evaluated.faults:
        status = result.status.get(fault.id)
        if status not in (FaultStatus.UNDETECTABLE, FaultStatus.DETECTED):
            continue
        test = exhaustive_detectable(circuit, fault)
        if status is FaultStatus.UNDETECTABLE and test is not None:
            problems.append(
                f"fault {fault.id} is called UNDETECTABLE but {test.bits} detects it"
            )
        if status is FaultStatus.DETECTED and test is None:
            problems.append(f"fault {fault.id} is DETECTED but is truly redundant")
    return problems
