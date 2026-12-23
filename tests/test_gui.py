"""The PDF writer and the work behind the window (the window itself needs a
screen, so it is checked by hand)."""

import re

import pytest

from fatag.gui import error_text, make_pdf_report
from fatag.model import NetlistError
from fatag.pdf import CHARS_PER_LINE, split_pages, text_to_pdf

C17 = "benchmarks/c17.bench"


def test_every_object_position_in_the_pdf_is_right():
    pdf = text_to_pdf("line\n" * 200)
    table_at = int(re.search(rb"startxref\n(\d+)", pdf)[1])
    assert pdf[table_at:].startswith(b"xref")
    positions = re.findall(rb"(\d{10}) 00000 n", pdf)
    for number, position in enumerate(positions, start=1):
        assert pdf[int(position) :].startswith(b"%d 0 obj" % number)


def test_long_lines_wrap_and_lose_nothing():
    line = "   v001 " + "01" * 150
    parts = [part for page in split_pages(line) for part in page]
    assert max(map(len, parts)) <= CHARS_PER_LINE
    assert "".join("".join(parts).split()) == "".join(line.split())


def test_special_characters_are_escaped():
    assert rb"\(FC\) a\\b ?" in text_to_pdf("(FC) a\\b \u062f")


def test_pdf_report_for_c17(tmp_path):
    netlist = tmp_path / "c17.bench"
    with open(C17, encoding="utf-8") as f:
        netlist.write_text(f.read(), encoding="utf-8")
    path, summary = make_pdf_report(netlist)
    assert path == tmp_path / "c17.report.pdf"
    assert path.read_bytes().startswith(b"%PDF-1.4")
    assert "Fault coverage 100.00%" in summary
    assert sorted(p.name for p in tmp_path.iterdir()) == ["c17.bench", path.name]


def test_bad_netlist_gives_the_usual_error_and_no_pdf(tmp_path):
    netlist = tmp_path / "bad.bench"
    netlist.write_text("INPUT(a)\nOUTPUT(z)\nz = NOT(b)\n")
    with pytest.raises(NetlistError) as e:
        make_pdf_report(netlist)
    assert error_text(e.value).startswith("ERROR E05 line 3:")
    assert [p.name for p in tmp_path.iterdir()] == ["bad.bench"]
