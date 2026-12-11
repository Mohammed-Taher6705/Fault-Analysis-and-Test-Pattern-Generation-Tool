"""Tests for the command line (spec §5.3): options, defaults, exit codes."""

import re
from pathlib import Path

import pytest

from fatag.cli import build_arg_parser, main, make_config
from tests.c17_golden import C17_BENCH

ERROR_LINE = re.compile(r"^ERROR \S+ line \d+: .+$")


def run(argv, capsys):
    """Run the CLI; return (exit code, stdout, stderr)."""
    code = main([str(a) for a in argv])
    out, err = capsys.readouterr()
    return code, out, err


def assert_one_error_line(err, code):
    lines = err.splitlines()
    assert len(lines) == 1, err
    assert ERROR_LINE.match(lines[0]), lines[0]
    assert lines[0].startswith(f"ERROR {code} line ")


def write(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text)
    return path


def config_for(*argv):
    return make_config(build_arg_parser().parse_args([str(a) for a in argv]))


def test_defaults():
    c = config_for("bench/c17.bench")
    assert c.mode == "atpg"
    assert c.vectors is None
    assert c.out == Path("bench/c17.report.txt")
    assert c.json == Path("bench/c17.report.json")
    assert c.collapse == "equiv"
    assert c.fill == "random"
    assert c.seed == 1
    assert c.backtrack_limit == 1000
    assert c.time_limit == 60.0
    assert c.drop is True


def test_every_option():
    c = config_for(
        "c17.bench",
        "--mode", "faultsim",
        "--vectors", "v.txt",
        "--out", "r.txt",
        "--json", "r.json",
        "--collapse", "none",
        "--fill", "zero",
        "--seed", "7",
        "--backtrack-limit", "50",
        "--time-limit", "2.5",
        "--no-drop",
    )  # fmt: skip
    assert (c.mode, c.vectors, c.out, c.json) == (
        "faultsim",
        Path("v.txt"),
        Path("r.txt"),
        Path("r.json"),
    )
    assert (c.collapse, c.fill, c.seed) == ("none", "zero", 7)
    assert (c.backtrack_limit, c.time_limit, c.drop) == (50, 2.5, False)


def test_success_exit_0(tmp_path, capsys):
    code, out, err = run([write(tmp_path, "c17.bench", C17_BENCH)], capsys)
    assert code == 0
    assert err == ""
    assert "Lines              : 17" in out


def test_fault_list_section(tmp_path, capsys):
    netlist = write(tmp_path, "c17.bench", C17_BENCH)
    _, out, _ = run([netlist], capsys)
    for line in [
        "   Uncollapsed faults           : 34",
        "   Uncollapsed SA0              : 17",
        "   Uncollapsed SA1              : 17",
        "   Collapsed faults             : 22",
        "   Collapsed SA0                : 11",
        "   Collapsed SA1                : 11",
        "   Evaluated list               : collapsed",
    ]:
        assert line in out.splitlines()
    _, out, _ = run([netlist, "--collapse", "none"], capsys)
    assert "   Evaluated list               : uncollapsed" in out.splitlines()


@pytest.mark.parametrize(
    "extra",
    [
        [],  # no netlist at all
        ["--mode", "fast"],
        ["--seed", "abc"],
        ["--unknown"],
        ["--mode", "faultsim"],  # needs --vectors
        ["--backtrack-limit", "-1"],
        ["--time-limit", "0"],
    ],
)
def test_usage_errors_exit_1(extra, tmp_path, capsys):
    netlist = [] if extra == [] else [write(tmp_path, "c17.bench", C17_BENCH)]
    code, out, err = run(netlist + extra, capsys)
    assert code == 1
    assert out == ""
    assert_one_error_line(err, "USAGE")


def test_missing_netlist_exit_1(tmp_path, capsys):
    code, _, err = run([tmp_path / "nope.bench"], capsys)
    assert code == 1
    assert_one_error_line(err, "IO")


def test_bad_vector_file_exit_1(tmp_path, capsys):
    netlist = write(tmp_path, "c17.bench", C17_BENCH)
    vectors = write(tmp_path, "v.txt", "10100\n101\n")  # line 2 is too short
    code, _, err = run([netlist, "--vectors", vectors], capsys)
    assert code == 1
    assert_one_error_line(err, "VECTORS")
    assert " line 2: " in err


def test_syntax_error_exit_2(tmp_path, capsys):
    netlist = write(tmp_path, "bad.bench", "INPUT(a)\nOUTPUT(y)\ny = NOT(a;\n")
    code, out, err = run([netlist], capsys)
    assert code == 2
    assert out == ""
    assert err == "ERROR E02 line 3: unexpected character ';' at column 10\n"


def test_semantic_error_exit_3(tmp_path, capsys):
    netlist = write(tmp_path, "bad.bench", "INPUT(a)\nOUTPUT(y)\ny = NOT(ghost)\n")
    code, _, err = run([netlist], capsys)
    assert code == 3
    assert err == "ERROR E05 line 3: net 'ghost' is never driven\n"


def test_no_report_written_on_error(tmp_path, capsys):
    netlist = write(tmp_path, "bad.bench", "INPUT(a)\n")  # no OUTPUT: E09
    code, _, _ = run([netlist], capsys)
    assert code == 3
    assert sorted(p.name for p in tmp_path.iterdir()) == ["bad.bench"]
