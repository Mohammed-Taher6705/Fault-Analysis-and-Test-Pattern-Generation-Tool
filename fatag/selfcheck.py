"""§8.3 consistency self-check, run on the rendered report before writing it.

The numbers are read back out of the report text with the grader's regex
(§8.1), so a formatting slip is caught as well as a counting bug.
check_report returns a list of problems; an empty list means the report
satisfies every §8.3 rule.
"""

from __future__ import annotations

import re

from fatag.coverage import compute_coverage, percent
from fatag.model import LineKind, Result

KEY_VALUE = re.compile(r"^\s*([A-Za-z0-9 ()/_-]+?)\s*:\s*(.+)$")
TABLE_HEADER = "   Fault id | Line             | Type | Detecting vector(s)"
APPENDIX = "APPENDIX A: TEST VECTORS"


def parse(text: str) -> tuple[dict[str, str], list[list[str]], dict[str, str]]:
    """(Key : value pairs of sections 1-4, table rows, {vector name: bits})."""
    lines = text.splitlines()
    table_at = lines.index(TABLE_HEADER)
    values = {}
    for line in lines[:table_at]:
        if m := KEY_VALUE.match(line):
            values[m[1]] = m[2]
    rows = []
    for line in lines[table_at + 1 :]:
        if not line:
            break
        rows.append([cell.strip() for cell in line.split("|")])
    appendix_at = lines.index(APPENDIX)
    vectors = dict(line.split() for line in lines[appendix_at + 1 :] if line)
    return values, rows, vectors


def check_report(result: Result, text: str) -> list[str]:
    try:
        return _check(result, *parse(text))
    except (KeyError, ValueError) as e:  # a key, section or number is missing
        return [f"report cannot be parsed: {e!r}"]


def _check(
    result: Result,
    v: dict[str, str],
    rows: list[list[str]],
    vectors: dict[str, str],
) -> list[str]:
    problems: list[str] = []

    def n(key: str) -> int:
        return int(v[key])

    def expect(ok: bool, message: str) -> None:
        if not ok:
            problems.append(message)

    # D + U + A = size of the evaluated list
    evaluated = "Collapsed" if v["Evaluated list"] == "collapsed" else "Uncollapsed"
    total = n(f"{evaluated} faults")
    detected = n("Faults detected")
    if "Undetectable" in v:  # ATPG report
        undetectable = n("Undetectable")
        found = detected + undetectable + n("Aborted")
        expect(found == total, f"D + U + A = {found}, evaluated list has {total}")
        patterns_key = "Patterns (after compaction)"
    else:  # fault simulation report: nothing is proven undetectable
        undetectable = 0
        found = detected + n("Not detected")
        expect(
            found == total,
            f"Detected + Not detected = {found}, evaluated list has {total}",
        )
        patterns_key = "Vectors simulated"

    # SA0 + SA1 = total; Uncollapsed = 2 x Lines; Lines = Nets + branches
    for kind in ("Uncollapsed", "Collapsed"):
        both = n(f"{kind} SA0") + n(f"{kind} SA1")
        expect(
            both == n(f"{kind} faults"),
            f"{kind} SA0 + SA1 = {both}, {kind} faults is {n(f'{kind} faults')}",
        )
    expect(
        n("Uncollapsed faults") == 2 * n("Lines"),
        f"Uncollapsed faults {n('Uncollapsed faults')} != 2 x Lines {n('Lines')}",
    )
    branches = sum(1 for ln in result.circuit.lines if ln.kind is not LineKind.STEM)
    expect(
        n("Lines") == n("Nets") + branches,
        f"Lines {n('Lines')} != Nets {n('Nets')} + branches {branches}",
    )

    # Gate-type counts sum to Gates; Nets = PIs + Gates
    type_sum = sum(int(item.split(":")[1]) for item in v["Gate types"].split())
    expect(
        type_sum == n("Gates"),
        f"gate-type counts sum to {type_sum}, Gates is {n('Gates')}",
    )
    expect(
        n("Nets") == n("Primary inputs") + n("Gates"),
        f"Nets {n('Nets')} != Primary inputs + Gates",
    )

    # Every percentage recomputes from the printed counts
    for label, key, expected in (
        ("FC", "Fault coverage (FC)", percent(detected, total)),
        ("TC", "Test coverage (TC)", percent(detected, total - undetectable)),
        ("AE", "ATPG effectiveness (AE)", percent(detected + undetectable, total)),
    ):
        expect(v[key] == expected, f"{label} is {v[key]}, recomputes to {expected}")

    # Category totals sum to the evaluated list; detections reproduce D
    cov = compute_coverage(result)
    for name, tallies in (
        ("SA0/SA1", cov.by_stuck_at),
        ("driver type", cov.by_driver),
        ("level", cov.by_level),
    ):
        cat_total = sum(t.total for t in tallies.values())
        cat_found = sum(t.detected for t in tallies.values())
        expect(cat_total == total, f"{name} categories hold {cat_total}, not {total}")
        expect(cat_found == detected, f"{name} categories detect {cat_found}")

    # Listed vectors = pattern count, each exactly PI bits of 0/1
    expect(
        len(vectors) == n(patterns_key),
        f"{len(vectors)} vectors listed, {patterns_key} is {n(patterns_key)}",
    )
    width = n("Primary inputs")
    bad = [
        name
        for name, bits in vectors.items()
        if not re.fullmatch(f"[01]{{{width}}}", bits)
    ]
    expect(not bad, f"vectors without exactly {width} 0/1 bits: {bad[:5]}")

    # Table: one row per fault; every named vector is in the appendix
    expect(len(rows) == total, f"{len(rows)} table rows, evaluated list has {total}")
    with_vector = [r for r in rows if r[3].startswith("v")]
    expect(len(with_vector) == detected, f"{len(with_vector)} rows name a vector")
    missing = sorted(
        {name for r in with_vector for name in r[3].split()} - vectors.keys()
    )
    expect(not missing, f"table names vectors not in the appendix: {missing[:5]}")
    return problems
