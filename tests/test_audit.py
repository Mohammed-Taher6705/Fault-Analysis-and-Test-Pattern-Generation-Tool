"""Regressions found in the check before the report: wide XOR gates, report
paths that would overwrite an input, file names the console cannot print."""

import io
import sys

import pytest

from fatag.cli import main
from fatag.dalg import DAlgState
from fatag.faults import build_fault_list
from fatag.model import FaultStatus
from fatag.parser import parse_bench

SMALL = "INPUT(a)\nINPUT(b)\nOUTPUT(z)\nz = NAND(a, b)\n"


def test_wide_xor_gate_is_searched_quickly():
    """30 side inputs used to mean building a list of 2^30 choices."""
    names = [f"x{i}" for i in range(31)]
    text = "".join(f"INPUT({n})\n" for n in names)
    text += f"OUTPUT(z)\nz = XOR({', '.join(names)})\n"
    circuit = parse_bench(text)
    for fault in build_fault_list(circuit).faults:
        assert DAlgState(circuit, fault).search(1000) is FaultStatus.DETECTED


@pytest.mark.parametrize("option", ["--out", "--json"])
def test_report_never_overwrites_the_netlist(tmp_path, capsys, option):
    netlist = tmp_path / "a.bench"
    netlist.write_text(SMALL)
    assert main([str(netlist), option, str(netlist)]) == 1
    assert capsys.readouterr().err.startswith("ERROR USAGE line 0:")
    assert netlist.read_text() == SMALL


def test_out_and_json_must_differ(tmp_path, capsys):
    netlist = tmp_path / "a.bench"
    netlist.write_text(SMALL)
    same = str(tmp_path / "r.txt")
    assert main([str(netlist), "--out", same, "--json", same]) == 1
    assert [p.name for p in tmp_path.iterdir()] == ["a.bench"]


def test_file_name_the_console_cannot_print(tmp_path, monkeypatch):
    netlist = tmp_path / "دائرة.bench"
    netlist.write_text(SMALL)
    console = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", console)
    assert main([str(netlist)]) == 0
    report = (tmp_path / "دائرة.report.txt").read_text(encoding="utf-8")
    assert "دائرة.bench" in report
