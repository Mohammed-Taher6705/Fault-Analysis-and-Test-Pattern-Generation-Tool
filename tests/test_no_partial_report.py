from fatag.cli import main
from tests.c17_golden import C17_BENCH


def setup(tmp_path):
    netlist = tmp_path / "c17.bench"
    netlist.write_text(C17_BENCH, encoding="utf-8")
    return netlist, tmp_path / "r.txt", tmp_path / "r.json"


def run(argv, capsys):
    code = main([str(a) for a in argv])
    out, err = capsys.readouterr()
    return code, out, err


def test_unwritable_json_leaves_no_text_report(tmp_path, capsys):
    netlist, out, _ = setup(tmp_path)
    bad_json = tmp_path / "missing" / "r.json"
    code, stdout, err = run([netlist, "--out", out, "--json", bad_json], capsys)
    assert code == 1 and err.startswith("ERROR IO")
    assert stdout == ""
    assert not out.exists()
    assert not list(tmp_path.glob("*.tmp"))


def test_failed_run_keeps_the_old_report(tmp_path, capsys):
    netlist, out, js = setup(tmp_path)
    out.write_text("old report\n", encoding="utf-8")
    bad_json = tmp_path / "missing" / "r.json"
    code, _, _ = run([netlist, "--out", out, "--json", bad_json], capsys)
    assert code == 1
    assert out.read_text(encoding="utf-8") == "old report\n"


def test_selfcheck_failure_writes_nothing(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr("fatag.cli.check_report", lambda result, text: ["boom"])
    netlist, out, js = setup(tmp_path)
    code, stdout, err = run([netlist, "--out", out, "--json", js], capsys)
    assert code == 1 and err.startswith("ERROR SELFCHECK")
    assert stdout == ""
    assert not out.exists() and not js.exists()


def test_netlist_error_writes_nothing(tmp_path, capsys):
    netlist, out, js = setup(tmp_path)
    netlist.write_text("INPUT(a)\nOUTPUT(y)\ny = FOO(a)\n", encoding="utf-8")
    code, stdout, _ = run([netlist, "--out", out, "--json", js], capsys)
    assert code == 2
    assert stdout == ""
    assert not out.exists() and not js.exists()


def test_success_writes_both_and_no_temporaries(tmp_path, capsys):
    netlist, out, js = setup(tmp_path)
    code, _, _ = run([netlist, "--out", out, "--json", js], capsys)
    assert code == 0
    assert out.exists() and js.exists()
    assert not list(tmp_path.glob("*.tmp"))
