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
    assert [line for line in lines if re.match(r"\d\. ", line)] == HEADERS


def test_every_data_line_matches_grader_regex(tmp_path, capsys):
    for line in make_report(tmp_path)[5:]:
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
