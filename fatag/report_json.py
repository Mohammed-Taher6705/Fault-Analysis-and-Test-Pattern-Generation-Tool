"""JSON companion (spec §8.4): the text report's content, machine-readable.

Top-level keys mirror §8.2: circuit, faults, atpg, coverage, detection_table,
vectors (plus netlist and date). Percentages are numbers with two decimals,
or null where the text report says N/A. Built from the same Result and the
same helpers as the text report, so the two always agree.
"""

from __future__ import annotations

import json
from datetime import datetime

from fatag.coverage import TYPE_ORDER, compute_coverage
from fatag.model import FaultStatus, Result
from fatag.report import (
    GATE_TYPE_ORDER,
    NO_VECTOR,
    collapsed_list,
    fault_name,
    vector_name,
)


def number(text: str) -> float | None:
    """'99.43%' -> 99.43; 'N/A' -> None."""
    return None if text == "N/A" else float(text.rstrip("%"))


def build_json(result: Result, date: datetime) -> dict:
    c = result.circuit
    config = result.config
    counts = c.gate_type_counts()
    full, collapsed = result.uncollapsed, collapsed_list(result)
    cov = compute_coverage(result)
    table = []
    for i, fault in enumerate(result.evaluated.faults, start=1):
        found = result.detected_by.get(fault.id, [])
        status = result.status.get(fault.id, FaultStatus.UNTESTED)
        table.append(
            {
                "fault_id": fault_name(i),
                "line": c.lines[fault.line].label(c),
                "type": f"SA{fault.stuck_at}",
                "status": "detected" if found else NO_VECTOR[status],
                "vectors": [vector_name(j) for j in found],
            }
        )
    return {
        "netlist": config.netlist.name,
        "date": f"{date:%Y-%m-%d %H:%M}",
        "circuit": {
            "primary_inputs": len(c.pis),
            "primary_outputs": len(c.pos),
            "gates": len(c.gates),
            "gate_types": {t.value: counts[t] for t in GATE_TYPE_ORDER},
            "nets": len(c.nets),
            "lines": len(c.lines),
            "levels": c.depth,
        },
        "faults": {
            "uncollapsed": {
                "total": len(full.faults),
                "sa0": full.count(0),
                "sa1": full.count(1),
            },
            "collapsing_method": "equivalence",
            "collapsed": {
                "total": len(collapsed.faults),
                "sa0": collapsed.count(0),
                "sa1": collapsed.count(1),
            },
            "evaluated_list": "collapsed"
            if result.evaluated.collapsed
            else "uncollapsed",
        },
        "atpg": {
            "mode": config.mode,
            "algorithm": result.algorithm,
            "seed": config.seed,
            "backtrack_limit": config.backtrack_limit,
            "time_limit_s": config.time_limit,
            "fill": config.fill,
            "fault_dropping": config.drop,
            "patterns_before_compaction": result.patterns_before_compaction,
            "patterns_after_compaction": len(result.vectors),
            "detected": result.count(FaultStatus.DETECTED),
            "undetectable": result.count(FaultStatus.UNDETECTABLE),
            "aborted": result.count(FaultStatus.ABORTED),
            "not_detected": result.count(FaultStatus.UNTESTED),
            "cpu_time_s": round(result.cpu_time, 2),
        },
        "coverage": {
            "fault_coverage": number(cov.fault_coverage),
            "test_coverage": number(cov.test_coverage),
            "atpg_effectiveness": number(cov.atpg_effectiveness),
            "sa0_fault_coverage": number(cov.by_stuck_at[0].coverage),
            "sa1_fault_coverage": number(cov.by_stuck_at[1].coverage),
            "by_driver_type": {
                t.value: number(cov.by_driver[t].coverage)
                for t in TYPE_ORDER
                if t in cov.by_driver
            },
            "by_level": {
                f"L{level}": number(tally.coverage)
                for level, tally in sorted(cov.by_level.items())
            },
        },
        "detection_table": table,
        "vectors": [
            {"id": vector_name(i), "bits": v.bits} for i, v in enumerate(result.vectors)
        ],
    }


def render_json(result: Result, date: datetime) -> str:
    return json.dumps(build_json(result, date), indent=2) + "\n"
