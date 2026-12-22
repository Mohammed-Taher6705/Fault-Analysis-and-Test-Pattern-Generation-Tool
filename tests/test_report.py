import re

from fatag.cli import main
from tests.c17_golden import C17_BENCH

KEY_VALUE = re.compile(r"^\s*([A-Za-z0-9 ()/_-]+?)\s*:\s*(.+)$")  # §8.1
HEADERS = [
    "1. CIRCUIT STATISTICS",
    "2. FAULT LIST",
    "3. TEST PATTERN GENERATION",
    "4. FAULT COVERAGE ANALYSIS",
]


def make_report(tmp_path, *extra):
    netlist = tmp_path / "c17.bench"
    netlist.write_text(C17_BENCH, encoding="utf-8")
    assert main([str(netlist), *extra]) == 0
    return (tmp_path / "c17.report.txt").read_text(encoding="utf-8").splitlines()


def values(lines):
    return {m[1]: m[2] for line in lines if (m := KEY_VALUE.match(line))}


def test_header(tmp_path, capsys):
    lines = make_report(tmp_path)
    assert lines[0] == lines[4] == "=" * 53
    assert lines[1] == "  FaTA-G Fault Analysis Report"
    assert lines[2] == "  Netlist : c17.bench"
    assert re.fullmatch(r"  Date    : \d{4}-\d{2}-\d{2} \d{2}:\d{2}", lines[3])


def test_section_headers_in_order(tmp_path, capsys):
    lines = make_report(tmp_path)
    found = [line for line in lines if re.match(r"\d\. ", line)]
    assert found == HEADERS + ["5. DETECTION TABLE (first detecting vector)"]


def test_every_data_line_matches_grader_regex(tmp_path, capsys):
    lines = make_report(tmp_path)
    end = next(i for i, line in enumerate(lines) if line.startswith("5. "))
    for line in lines[5:end]:  # sections 1-4; the table is not Key : value
        if line and line not in HEADERS:
            assert KEY_VALUE.match(line), line


def test_c17_values(tmp_path, capsys):
    v = values(make_report(tmp_path))
    assert v["Gate types"] == "AND:0 OR:0 NOT:0 NAND:6 NOR:0 XOR:0 XNOR:0 BUFF:0"
    assert (v["Primary inputs"], v["Gates"], v["Nets"], v["Lines"]) == (
        "5",
        "6",
        "11",
        "17",
    )
    assert v["Levels (max depth)"] == "3"
    assert (v["Uncollapsed faults"], v["Collapsed faults"]) == ("34", "22")
    assert v["Algorithm"] == "D-algorithm"
    assert v["Faults detected"] == "22"
    assert v["Fault coverage (FC)"] == "100.00%"


def test_collapse_none_still_counts_both_lists(tmp_path, capsys):
    v = values(make_report(tmp_path, "--collapse", "none"))
    assert v["Evaluated list"] == "uncollapsed"
    assert v["Collapsed faults"] == "22"


def test_stdout_is_the_report(tmp_path, capsys):
    lines = make_report(tmp_path)
    assert capsys.readouterr().out.splitlines() == lines


TABLE_HEADER = "   Fault id | Line             | Type | Detecting vector(s)"


def table_rows(lines):
    """Section 5 rows as [fault id, line, type, vectors]."""
    start = lines.index(TABLE_HEADER) + 1
    rows = []
    for line in lines[start:]:
        if not line:
            break
        rows.append([cell.strip() for cell in line.split("|")])
    return rows


def appendix(lines):
    """Appendix A as {vector name: bits}."""
    start = lines.index("APPENDIX A: TEST VECTORS") + 1
    return dict(line.split() for line in lines[start:] if line)


def test_detection_table_has_one_row_per_fault(tmp_path, capsys):
    rows = table_rows(make_report(tmp_path))
    assert [r[0] for r in rows] == [f"F{n:03d}" for n in range(1, 23)]
    assert {r[2] for r in rows} == {"SA0", "SA1"}


def test_appendix_matches_pattern_count_and_width(tmp_path, capsys):
    lines = make_report(tmp_path)
    vectors = appendix(lines)
    assert len(vectors) == int(values(lines)["Patterns (after compaction)"])
    assert all(re.fullmatch(r"[01]{5}", bits) for bits in vectors.values())


def test_first_vector_only_and_in_appendix(tmp_path, capsys):
    lines = make_report(tmp_path)
    vectors = appendix(lines)
    for row in table_rows(lines):
        assert row[3] in vectors  # one name, and it exists


def test_no_drop_lists_all_detecting_vectors(tmp_path, capsys):
    lines = make_report(tmp_path, "--no-drop")
    assert "5. DETECTION TABLE (all detecting vectors)" in lines
    rows = table_rows(lines)
    vectors = appendix(lines)
    assert any(len(r[3].split()) > 1 for r in rows)
    assert all(name in vectors for r in rows for name in r[3].split())
