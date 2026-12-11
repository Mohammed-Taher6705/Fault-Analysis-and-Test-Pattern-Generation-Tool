"""Core data structures shared by every FaTA-G module.

This file is the contract between modules: the parser builds a Circuit,
the fault engine turns it into Faults, the simulators and ATPG consume
Vectors, and everything ends up in a Result that the reporter prints.
Change it only after both team members agree.

Conventions
- Nets, gates, lines and faults are referred to by integer id (their index
  in the Circuit's lists), not by object reference. Ids are dense, start at
  0, and follow netlist order, so output is deterministic for a fixed seed.
- Spec references (section numbers) point to FaTA-G_spec_v2.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, IntEnum
from pathlib import Path

# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


class GateType(Enum):
    """Driver of a net. INPUT marks a primary input (no gate)."""

    INPUT = "INPUT"
    AND = "AND"
    OR = "OR"
    NAND = "NAND"
    NOR = "NOR"
    XOR = "XOR"
    XNOR = "XNOR"
    NOT = "NOT"
    BUFF = "BUFF"  # the parser maps the BUF alias to this


class Logic(IntEnum):
    """Five-valued algebra (§2). Two- and three-valued code uses ZERO/ONE/X."""

    ZERO = 0
    ONE = 1
    X = 2
    D = 3  # good 1 / faulty 0
    DBAR = 4  # good 0 / faulty 1


class LineKind(Enum):
    """§4.1: every net is a stem; fanout > 1 adds one branch per connection."""

    STEM = "stem"
    BRANCH = "branch"  # connection into a gate input pin
    PO_BRANCH = "po_branch"  # PO tap on a net that also feeds gates (§4.2)


class FaultStatus(Enum):
    UNTESTED = "untested"
    DETECTED = "detected"
    UNDETECTABLE = "undetectable"  # proven redundant by exhausted search
    ABORTED = "aborted"  # hit backtrack or time limit


# ---------------------------------------------------------------------------
# Circuit graph (built by the parser, read-only afterwards)
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Net:
    """A named signal: each PI and each gate output (§4.1)."""

    id: int
    name: str
    driver: int | None  # gate id, or None for a primary input
    sinks: list[tuple[int, int]] = field(default_factory=list)  # (gate id, pin)
    is_pi: bool = False
    is_po: bool = False
    level: int = 0  # PIs are 0; gate output = 1 + max input level

    @property
    def fanout(self) -> int:
        """Gate input pins driven, plus 1 if the net is also a PO."""
        return len(self.sinks) + (1 if self.is_po else 0)


@dataclass(slots=True)
class Gate:
    id: int
    type: GateType  # never INPUT
    inputs: list[int]  # net ids, in netlist order
    output: int  # net id
    line_no: int  # source line in the .bench file, for diagnostics


@dataclass(slots=True)
class Line:
    """A fault site: a stem or a fanout branch (§4.1)."""

    id: int
    kind: LineKind
    net: int  # the net this line belongs to
    sink: tuple[int, int] | None = None  # (gate id, pin) for BRANCH, else None

    def label(self, circuit: Circuit) -> str:
        """Name used in reports, e.g. 'G3gat' or 'G3gat->G11gat'.

        A PO tap is 'G16gat->PO'. If one gate reads the net on several pins,
        the pin is added: 'a->y pin 1'.
        """
        net = circuit.nets[self.net]
        if self.kind is LineKind.STEM:
            return net.name
        if self.kind is LineKind.PO_BRANCH:
            return f"{net.name}->PO"
        gate_id, pin = self.sink
        target = circuit.nets[circuit.gates[gate_id].output].name
        if sum(1 for g, _ in net.sinks if g == gate_id) > 1:
            return f"{net.name}->{target} pin {pin}"
        return f"{net.name}->{target}"


@dataclass(slots=True)
class Circuit:
    name: str
    nets: list[Net]
    gates: list[Gate]
    pis: list[int]  # net ids in declared INPUT order (= vector bit order)
    pos: list[int]  # net ids in declared OUTPUT order
    lines: list[Line] = field(default_factory=list)
    net_by_name: dict[str, int] = field(default_factory=dict)
    topo_order: list[int] = field(default_factory=list)  # gate ids, by level
    stem_line: list[int] = field(default_factory=list)  # net id -> stem line id

    @property
    def depth(self) -> int:
        return max((n.level for n in self.nets), default=0)

    def gate_type_counts(self) -> dict[GateType, int]:
        """Gates per type, every type listed (zeros included), INPUT excluded."""
        counts = {t: 0 for t in GateType if t is not GateType.INPUT}
        for gate in self.gates:
            counts[gate.type] += 1
        return counts


# ---------------------------------------------------------------------------
# Faults
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Fault:
    """Single stuck-at fault on a line. Status lives in Result, not here."""

    id: int
    line: int  # line id
    stuck_at: int  # 0 or 1

    def __post_init__(self) -> None:
        if self.stuck_at not in (0, 1):
            raise ValueError(f"stuck_at must be 0 or 1, got {self.stuck_at}")


@dataclass(slots=True)
class FaultList:
    faults: list[Fault]
    collapsed: bool  # True for --collapse equiv
    # collapsed list only: representative fault id -> fault ids it stands for
    classes: dict[int, list[int]] = field(default_factory=dict)

    def count(self, stuck_at: int) -> int:
        return sum(1 for f in self.faults if f.stuck_at == stuck_at)


# ---------------------------------------------------------------------------
# Vectors
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Vector:
    """One PI assignment in declared INPUT order. 'X' = unassigned (ATPG cube)."""

    bits: str  # characters '0', '1', 'X'

    def __post_init__(self) -> None:
        bad = set(self.bits) - {"0", "1", "X"}
        if bad:
            raise ValueError(f"invalid vector characters: {sorted(bad)}")

    @property
    def is_complete(self) -> bool:
        return "X" not in self.bits

    def __str__(self) -> str:
        return self.bits


# ---------------------------------------------------------------------------
# Run configuration (mirrors the CLI in §5.3)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Config:
    netlist: Path
    mode: str = "atpg"  # "atpg" | "faultsim"
    vectors: Path | None = None  # required in faultsim mode
    out: Path | None = None  # default: <netlist>.report.txt
    json: Path | None = None  # default: <netlist>.report.json
    collapse: str = "equiv"  # "equiv" | "none"
    fill: str = "random"  # "random" | "zero"
    seed: int = 1
    backtrack_limit: int = 1000
    time_limit: float = 60.0
    drop: bool = True  # False with --no-drop


# ---------------------------------------------------------------------------
# Result (filled by fault sim / ATPG, read by coverage and reports)
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class Result:
    config: Config
    circuit: Circuit
    uncollapsed: FaultList
    evaluated: FaultList  # collapsed unless --collapse none
    algorithm: str = "D-algorithm"
    status: dict[int, FaultStatus] = field(default_factory=dict)  # fault id ->
    detected_by: dict[int, list[int]] = field(default_factory=dict)  # -> vec idx
    patterns_before_compaction: int = 0
    vectors: list[Vector] = field(default_factory=list)  # final, after compaction
    cpu_time: float = 0.0

    def count(self, status: FaultStatus) -> int:
        return sum(1 for s in self.status.values() if s is status)


# ---------------------------------------------------------------------------
# Errors (§5.3, §6)
# ---------------------------------------------------------------------------


class NetlistError(Exception):
    """Parser diagnostic. The CLI prints 'ERROR <code> line <n>: <message>'."""

    def __init__(self, code: str, line_no: int | None, message: str) -> None:
        super().__init__(message)
        self.code = code  # "E01" .. "E10"
        self.line_no = line_no
        self.message = message

    @property
    def exit_code(self) -> int:
        """2 for syntax errors, 3 for semantic errors (§5.3)."""
        return 2 if self.code in ("E01", "E02", "E03", "E10") else 3
