"""The PDF writer and the work behind the window (the window itself needs a
screen, so it is checked by hand)."""

import re
from pathlib import Path

import pytest

from fatag.cli import UsageError
from fatag.gui import analyse, describe, error_text, save_pdf, tiles
from fatag.model import FaultStatus, GateType, LineKind, NetlistError
from fatag.pdf import CHARS_PER_LINE, split_pages, text_to_pdf
from fatag.view import (
    HALF_HEIGHT,
    TIP,
    coverage_curve,
    fault_effect,
    gate_shape,
    layout,
)

BENCHMARKS = Path("benchmarks")


def copy(name, folder):
    """A private copy, so no PDF is written into benchmarks/."""
    target = folder / name
    target.write_text((BENCHMARKS / name).read_text(encoding="utf-8"), encoding="utf-8")
    return target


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


def test_full_and_summary_pdf(tmp_path):
    result, text = analyse(copy("c17.bench", tmp_path))
    path = save_pdf(result, text)
    assert path == tmp_path / "c17.report.pdf"
    full = path.read_bytes()
    assert b"APPENDIX A" in full and b"COVERAGE GRAPH" in full
    assert save_pdf(result, text, summary_only=True) == path
    short = path.read_bytes()
    assert b"4. FAULT COVERAGE" in short and b"COVERAGE GRAPH" in short
    assert b"APPENDIX A" not in short and b"5. DETECTION" not in short
    assert sorted(p.name for p in tmp_path.iterdir()) == ["c17.bench", path.name]


def test_bad_netlist_gives_the_usual_error(tmp_path):
    netlist = tmp_path / "bad.bench"
    netlist.write_text("INPUT(a)\nOUTPUT(z)\nz = NOT(b)\n")
    with pytest.raises(NetlistError) as e:
        analyse(netlist)
    assert error_text(e.value).startswith("ERROR E05 line 3:")


def test_own_vectors_alone_or_with_atpg(tmp_path):
    netlist = copy("c17.bench", tmp_path)
    vectors = tmp_path / "my.vec"
    vectors.write_text("10101\n01110\n")
    result, _text = analyse(netlist, vectors, only_vectors=True)
    assert [v.bits for v in result.vectors] == ["10101", "01110"]
    assert "Not detected" in dict(tiles(result))
    result, _text = analyse(netlist, vectors, only_vectors=False)
    assert dict(tiles(result))["Fault coverage"] == "100.00%"
    vectors.write_text("101\n")
    with pytest.raises(UsageError):
        analyse(netlist, vectors, only_vectors=True)


@pytest.mark.parametrize("name", ["c17.bench", "c432.bench"])
def test_curve_and_fault_effects_agree_with_the_result(name, tmp_path):
    result, _text = analyse(copy(name, tmp_path))
    curve = coverage_curve(result)
    assert len(curve) == len(result.vectors) + 1
    assert curve == sorted(curve)
    assert curve[-1] == result.count(FaultStatus.DETECTED)
    circuit = result.circuit
    for fault in result.evaluated.faults:
        assert describe(result, fault)
        for index, vector in enumerate(result.vectors):
            found = result.detected_by.get(fault.id)
            if found and index > found[0]:
                break  # only the first detecting vector is recorded
            path = fault_effect(circuit, fault, vector).path
            assert bool(path) == (found is not None and index == found[0])
        if found:
            path = fault_effect(circuit, fault, result.vectors[found[0]]).path
            assert path[0] == circuit.lines[fault.line].net
            assert circuit.nets[path[-1]].is_po
            for net, after in zip(path, path[1:], strict=False):
                assert net in circuit.gates[circuit.nets[after].driver].inputs


def test_layout_places_every_wire(tmp_path):
    result, _text = analyse(copy("c17.bench", tmp_path))
    circuit = result.circuit
    plan = layout(circuit)
    assert len(set(plan.place.values())) == len(plan.place)  # nothing overlaps
    for gate in circuit.gates:
        for net in gate.inputs:
            wire = plan.wire(circuit, net, ("net", gate.output))
            columns = [plan.place[node][0] for node in wire]
            start = circuit.nets[net].level
            assert columns == list(range(start, start + len(columns)))


def test_output_tap_fault(tmp_path):
    """b is an output and feeds a gate, so its output tap is a separate line."""
    netlist = tmp_path / "tap.bench"
    netlist.write_text(
        "INPUT(a)\nOUTPUT(b)\nOUTPUT(c)\nb = NOT(a)\nc = NOT(b)\n", encoding="utf-8"
    )
    result, _text = analyse(netlist)
    circuit = result.circuit
    taps = [
        f
        for f in result.evaluated.faults
        if circuit.lines[f.line].kind is LineKind.PO_BRANCH
    ]
    assert len(taps) == 2
    for fault in taps:
        vector = result.vectors[result.detected_by[fault.id][0]]
        assert fault_effect(circuit, fault, vector).path == [circuit.net_by_name["b"]]


@pytest.mark.parametrize("kind", [k for k in GateType if k is not GateType.INPUT])
def test_every_gate_type_has_its_own_symbol(kind):
    shape = gate_shape(kind)
    assert shape.inverted == (kind.value in ("NAND", "NOR", "XNOR", "NOT"))
    assert bool(shape.extra) == (kind.value in ("XOR", "XNOR"))
    assert max(x for x, _y in shape.body) == pytest.approx(TIP)
    assert {abs(y) for _x, y in shape.body if abs(y) > HALF_HEIGHT} == set()
    for x, y in shape.extra or [p for p in shape.body if p[0] < 0]:
        assert shape.input_x(y) <= x + 0.01  # a wire never enters the body
    others = [gate_shape(k) for k in GateType if k not in (kind, GateType.INPUT)]
    assert shape not in others
