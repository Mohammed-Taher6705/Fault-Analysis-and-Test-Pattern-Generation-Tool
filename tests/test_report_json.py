import json

from fatag.cli import main
from fatag.selfcheck import parse
from tests.c17_golden import C17_BENCH

TOP_KEYS = {
    "netlist",
    "date",
    "circuit",
    "faults",
    "atpg",
    "coverage",
    "detection_table",
    "vectors",
}


def make_both(tmp_path, *extra):
    netlist = tmp_path / "c17.bench"
    netlist.write_text(C17_BENCH, encoding="utf-8")
    assert main([str(netlist), *extra]) == 0
    text = (tmp_path / "c17.report.txt").read_text(encoding="utf-8")
    data = json.loads((tmp_path / "c17.report.json").read_text(encoding="utf-8"))
    return text, data


def test_top_level_keys(tmp_path, capsys):
    _, data = make_both(tmp_path)
    assert set(data) == TOP_KEYS


def test_json_agrees_with_text_report(tmp_path, capsys):
    text, data = make_both(tmp_path)
    values, rows, vectors = parse(text)
    c, f, a, cov = data["circuit"], data["faults"], data["atpg"], data["coverage"]
    assert c["primary_inputs"] == int(values["Primary inputs"])
    assert (
        " ".join(f"{k}:{n}" for k, n in c["gate_types"].items()) == values["Gate types"]
    )
    assert f["collapsed"]["total"] == int(values["Collapsed faults"])
    assert a["detected"] == int(values["Faults detected"])
    assert a["patterns_after_compaction"] == len(vectors)
    assert f"{cov['fault_coverage']:.2f}%" == values["Fault coverage (FC)"]
    assert [r["fault_id"] for r in data["detection_table"]] == [r[0] for r in rows]
    assert {v["id"]: v["bits"] for v in data["vectors"]} == vectors
    assert data["date"] in text  # same Date line in both files


def test_no_drop_lists_all_vectors(tmp_path, capsys):
    _, data = make_both(tmp_path, "--no-drop")
    assert data["atpg"]["fault_dropping"] is False
    assert any(len(r["vectors"]) > 1 for r in data["detection_table"])
