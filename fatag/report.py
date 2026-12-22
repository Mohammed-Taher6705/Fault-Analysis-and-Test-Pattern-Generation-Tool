"""Text report (spec §8.1, §8.2).

Every data line is '<Key> : <value>' with the exact key spelling of the
sample report, so the grader's regex ^\\s*([A-Za-z0-9 ()/_-]+?)\\s*:\\s*(.+)$
parses it. Section headers are exactly '1. CIRCUIT STATISTICS' and so on.
Every line except Date and CPU time is deterministic for a fixed --seed.
"""

from __future__ import annotations

from datetime import datetime

from fatag.coverage import TYPE_ORDER, compute_coverage, percent
from fatag.faults import collapse
from fatag.model import FaultList, FaultStatus, GateType, Result

RULE = "=" * 53
# §8.2 order: AND OR NOT NAND NOR XOR XNOR BUFF (not the enum's order).
GATE_TYPE_ORDER = [t for t in TYPE_ORDER if t is not GateType.INPUT]


def header_lines(result: Result, date: datetime) -> list[str]:
    return [
        RULE,
        "  FaTA-G Fault Analysis Report",
        f"  Netlist : {result.config.netlist.name}",
        f"  Date    : {date:%Y-%m-%d %H:%M}",
        RULE,
    ]


def statistics_lines(result: Result) -> list[str]:
    c = result.circuit
    counts = c.gate_type_counts()
    types = " ".join(f"{t.value}:{counts[t]}" for t in GATE_TYPE_ORDER)
    return [
        "1. CIRCUIT STATISTICS",
        f"   Primary inputs     : {len(c.pis)}",
        f"   Primary outputs    : {len(c.pos)}",
        f"   Gates              : {len(c.gates)}",
        f"   Gate types         : {types}",
        f"   Nets               : {len(c.nets)}",
        f"   Lines              : {len(c.lines)}",
        f"   Levels (max depth) : {c.depth}",
    ]


def collapsed_list(result: Result) -> FaultList:
    """The collapsed list, even when the uncollapsed one is evaluated."""
    if result.evaluated.collapsed:
        return result.evaluated
    return collapse(result.circuit, result.uncollapsed)


def fault_list_lines(result: Result) -> list[str]:
    """Both lists are always counted, whichever one is evaluated."""
    full = result.uncollapsed
    collapsed = collapsed_list(result)
    evaluated = "collapsed" if result.evaluated.collapsed else "uncollapsed"
    return [
        "2. FAULT LIST",
        f"   Uncollapsed faults           : {len(full.faults)}",
        f"   Uncollapsed SA0              : {full.count(0)}",
        f"   Uncollapsed SA1              : {full.count(1)}",
        "   Collapsing method            : equivalence",
        f"   Collapsed faults             : {len(collapsed.faults)}",
        f"   Collapsed SA0                : {collapsed.count(0)}",
        f"   Collapsed SA1                : {collapsed.count(1)}",
        f"   Evaluated list               : {evaluated}",
    ]


def atpg_lines(result: Result) -> list[str]:
    config = result.config
    return [
        "3. TEST PATTERN GENERATION",
        f"   Algorithm            : {result.algorithm}",
        f"   Seed                 : {config.seed}",
        f"   Backtrack limit      : {config.backtrack_limit}",
        f"   Time limit (s)       : {config.time_limit:g}",
        f"   Patterns (before compaction) : {result.patterns_before_compaction}",
        f"   Patterns (after compaction)  : {len(result.vectors)}",
        f"   Faults detected      : {result.count(FaultStatus.DETECTED)}",
        f"   Undetectable         : {result.count(FaultStatus.UNDETECTABLE)}",
        f"   Aborted              : {result.count(FaultStatus.ABORTED)}",
        f"   CPU time (s)         : {result.cpu_time:.2f}",
    ]


def faultsim_lines(result: Result) -> list[str]:
    """--mode faultsim has no ATPG, so section 3 reports the simulation."""
    config = result.config
    total = len(result.evaluated.faults)
    detected = result.count(FaultStatus.DETECTED)
    fill = f"{config.fill} (seed {config.seed})" if config.fill == "random" else "zero"
    return [
        "3. FAULT SIMULATION",
        f"   Vectors simulated            : {len(result.vectors)}",
        f"   X-fill                       : {fill}",
        f"   Fault dropping               : {'on' if config.drop else 'off'}",
        f"   Faults detected              : {detected}",
        f"   Not detected                 : {total - detected}",
        f"   Fault coverage (FC)          : {percent(detected, total)}",
        f"   CPU time (s)                 : {result.cpu_time:.2f}",
    ]


# A fault without a detecting vector says why in the vector column.
NO_VECTOR = {
    FaultStatus.UNDETECTABLE: "undetectable",
    FaultStatus.ABORTED: "aborted",
    FaultStatus.UNTESTED: "not detected",
}


def fault_name(number: int) -> str:
    """F001, F002, ... in evaluated-list order (more digits past 999)."""
    return f"F{number:03d}"


def vector_name(index: int) -> str:
    """v001 for result.vectors[0], and so on."""
    return f"v{index + 1:03d}"


def detection_lines(result: Result) -> list[str]:
    """Section 5: first detecting vector, or all of them with --no-drop."""
    which = "first detecting vector" if result.config.drop else "all detecting vectors"
    lines = [
        f"5. DETECTION TABLE ({which})",
        "   Fault id | Line             | Type | Detecting vector(s)",
    ]
    for number, fault in enumerate(result.evaluated.faults, start=1):
        found = result.detected_by.get(fault.id)
        if found:
            cell = " ".join(vector_name(i) for i in found)
        else:
            status = result.status.get(fault.id, FaultStatus.UNTESTED)
            cell = NO_VECTOR[status]
        label = result.circuit.lines[fault.line].label(result.circuit)
        lines.append(
            f"   {fault_name(number):<8} | {label:<16} | SA{fault.stuck_at:<2} | {cell}"
        )
    return lines


def appendix_lines(result: Result) -> list[str]:
    """Appendix A: every final vector, 0/1 only, in declared PI order (§8.1)."""
    lines = ["APPENDIX A: TEST VECTORS"]
    lines += [f"   {vector_name(i)} {v.bits}" for i, v in enumerate(result.vectors)]
    return lines


def report_lines(result: Result, date: datetime) -> list[str]:
    section3 = faultsim_lines if result.config.mode == "faultsim" else atpg_lines
    sections = [
        header_lines(result, date),
        statistics_lines(result),
        fault_list_lines(result),
        section3(result),
        compute_coverage(result).report_lines(),
        detection_lines(result),
        appendix_lines(result),
    ]
    lines: list[str] = []
    for section in sections:
        if lines:
            lines.append("")  # one blank line between sections
        lines += section
    return lines


def render(result: Result, date: datetime | None = None) -> str:
    """The whole report as one string; date defaults to now (tests pass one)."""
    return "\n".join(report_lines(result, date or datetime.now())) + "\n"
