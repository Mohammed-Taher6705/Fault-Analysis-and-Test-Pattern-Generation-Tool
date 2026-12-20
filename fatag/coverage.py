"""Coverage analysis (spec §4.4 and report section 4, §8.2).

D = detected, U = undetectable (proven redundant), A = aborted, T = total
faults in the evaluated list (collapsed unless --collapse none).

    Fault coverage (FC)      = D / T
    Test coverage (TC)       = D / (T - U)
    ATPG effectiveness (AE)  = (D + U) / T

Every percentage has two decimals, rounded half-up, and is "N/A" when its
denominator is 0. Faults that are none of D/U/A (UNTESTED, e.g. after a
plain fault simulation) count in T only.

Per-category lines use fault coverage (detected / faults in the category),
so the category counts, weighted by category size, give back the overall
FC, and the category sizes add up to T (§8.3):
- SA0 / SA1: by stuck-at value.
- Driver type: a stem fault belongs to the type of the gate driving its net
  (INPUT for a PI); a branch fault to the type of the gate at its sink; a
  PO tap (PO_BRANCH) to the driver type. Types with no faults are left out.
- Level: the level of the fault's stem net (§4.1).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from fatag.model import Circuit, Fault, FaultStatus, GateType, LineKind, Result

# Order used in report lines: INPUT first, then the order of the spec's
# sample "Gate types" line (§8.2).
TYPE_ORDER = [
    GateType.INPUT,
    GateType.AND,
    GateType.OR,
    GateType.NOT,
    GateType.NAND,
    GateType.NOR,
    GateType.XOR,
    GateType.XNOR,
    GateType.BUFF,
]


def percent(part: int, whole: int) -> str:
    """'12.34%' rounded half-up to two decimals; 'N/A' when whole is 0."""
    if whole == 0:
        return "N/A"
    value = Decimal(100 * part) / Decimal(whole)
    return f"{value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)}%"


@dataclass(slots=True)
class Tally:
    """Faults in one category and how many of them are detected."""

    total: int = 0
    detected: int = 0

    @property
    def coverage(self) -> str:
        return percent(self.detected, self.total)


@dataclass(slots=True)
class Coverage:
    total: int  # T
    detected: int  # D
    undetectable: int  # U
    aborted: int  # A
    by_stuck_at: dict[int, Tally] = field(default_factory=dict)  # 0, 1
    by_driver: dict[GateType, Tally] = field(default_factory=dict)
    by_level: dict[int, Tally] = field(default_factory=dict)

    @property
    def fault_coverage(self) -> str:
        return percent(self.detected, self.total)

    @property
    def test_coverage(self) -> str:
        return percent(self.detected, self.total - self.undetectable)

    @property
    def atpg_effectiveness(self) -> str:
        return percent(self.detected + self.undetectable, self.total)

    def driver_line(self) -> str:
        """e.g. 'INPUT:100.00% NAND:100.00%' (types with faults only)."""
        return " ".join(
            f"{t.value}:{self.by_driver[t].coverage}"
            for t in TYPE_ORDER
            if t in self.by_driver
        )

    def level_line(self) -> str:
        """e.g. 'L0:100.00% L1:100.00%'."""
        return " ".join(
            f"L{level}:{tally.coverage}"
            for level, tally in sorted(self.by_level.items())
        )

    def report_lines(self) -> list[str]:
        """Section 4 of the report, exactly as in §8.2."""
        return [
            "4. FAULT COVERAGE ANALYSIS",
            f"   Fault coverage (FC)         : {self.fault_coverage}",
            f"   Test coverage (TC)          : {self.test_coverage}",
            f"   ATPG effectiveness (AE)     : {self.atpg_effectiveness}",
            f"   SA0 fault coverage          : {self.by_stuck_at[0].coverage}",
            f"   SA1 fault coverage          : {self.by_stuck_at[1].coverage}",
            f"   Coverage by driver type     : {self.driver_line()}",
            f"   Coverage by level           : {self.level_line()}",
        ]


def driver_type(circuit: Circuit, fault: Fault) -> GateType:
    """The category of a fault in 'Coverage by driver type' (see top)."""
    line = circuit.lines[fault.line]
    if line.kind is LineKind.BRANCH:
        gate_id, _pin = line.sink
        return circuit.gates[gate_id].type
    driver = circuit.nets[line.net].driver  # STEM and PO_BRANCH
    return GateType.INPUT if driver is None else circuit.gates[driver].type


def fault_level(circuit: Circuit, fault: Fault) -> int:
    """The level of the fault's stem net."""
    return circuit.nets[circuit.lines[fault.line].net].level


def compute_coverage(result: Result) -> Coverage:
    """All section-4 figures for a Result (ATPG or fault simulation)."""
    circuit = result.circuit
    faults = result.evaluated.faults
    status = result.status
    cov = Coverage(
        total=len(faults),
        detected=sum(1 for f in faults if status.get(f.id) is FaultStatus.DETECTED),
        undetectable=sum(
            1 for f in faults if status.get(f.id) is FaultStatus.UNDETECTABLE
        ),
        aborted=sum(1 for f in faults if status.get(f.id) is FaultStatus.ABORTED),
        by_stuck_at={0: Tally(), 1: Tally()},
    )
    for fault in faults:
        found = status.get(fault.id) is FaultStatus.DETECTED
        for tally in (
            cov.by_stuck_at[fault.stuck_at],
            cov.by_driver.setdefault(driver_type(circuit, fault), Tally()),
            cov.by_level.setdefault(fault_level(circuit, fault), Tally()),
        ):
            tally.total += 1
            tally.detected += found
    return cov
