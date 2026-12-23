"""Gate-level Verilog input: same circuit as .bench, same error codes."""

from pathlib import Path

import pytest

from fatag.cli import main
from fatag.model import NetlistError, Vector
from fatag.parser import read_bench
from fatag.sim2 import simulate
from fatag.verilog import parse_verilog

VERILOG = sorted(Path("benchmarks/verilog").glob("*.v"))


def truth(body, inputs="a, b"):
    """Output y of a small module for every input combination, as one string."""
    circuit = parse_verilog(f"module m(input {inputs}, output y);\n{body}\nendmodule")
    n = len(circuit.pis)
    vectors = [Vector(f"{k:0{n}b}") for k in range(2**n)]
    return "".join(simulate(circuit, vectors))


@pytest.mark.parametrize("path", VERILOG, ids=lambda p: p.stem)
def test_benchmark_gives_the_same_circuit_as_its_bench_file(path):
    circuit = parse_verilog(path.read_text(encoding="utf-8"), path.stem)
    bench = read_bench(Path("benchmarks") / f"{path.stem}.bench")
    assert circuit.nets == bench.nets
    assert circuit.lines == bench.lines
    assert (circuit.pis, circuit.pos) == (bench.pis, bench.pos)
    assert circuit.topo_order == bench.topo_order
    for gate, other in zip(circuit.gates, bench.gates, strict=True):
        assert (gate.type, gate.inputs, gate.output) == (
            other.type,
            other.inputs,
            other.output,
        )


def test_there_are_verilog_benchmarks():
    assert len(VERILOG) == 11


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("and (y, a, b);", "0001"),
        ("nand #2 g1 (y, a, b);", "1110"),
        ("nor #(1, 2) g1 (y, a, b);", "1000"),
        ("assign y = a & b;", "0001"),
        ("assign y = (a | b);", "0111"),
        ("assign y = ~(a | b);", "1000"),
        ("assign y = a ^ b;", "0110"),
        ("assign y = a ~^ b;", "1001"),
        ("assign y = ~(a ^~ b);", "0110"),
        ("assign y = ~a;", "1100"),
        ("assign y = b;", "0101"),
        ("wire n = a & b; not (y, n);", "1110"),
        ("wire n; assign n = ~a, y = n & b;", "0100"),
        ("wire p, q; and g1 (p, a, b), g2 (q, a, a); or (y, p, q);", "0011"),
        ("wire p, q; not (p, q, a); and (y, p, q, b);", "0100"),
        ("/* two\nlines */ buf (y, a); // end", "0011"),
    ],
)
def test_supported_statements(body, expected):
    assert truth(body) == expected


def test_bus_is_one_net_per_bit_in_declared_order():
    circuit = parse_verilog(
        "`timescale 1ns/1ps\nmodule m(a, y);\ninput [2:0] a;\noutput [0:1] y;\n"
        "and (y[0], a[2], a[1]);\nassign y[1] = ~a[0];\nendmodule\n"
    )
    assert [circuit.nets[n].name for n in circuit.pis] == ["a[2]", "a[1]", "a[0]"]
    assert [circuit.nets[n].name for n in circuit.pos] == ["y[0]", "y[1]"]


HEAD = "module m(a, b, y);\ninput a, b;\noutput y;\n"


@pytest.mark.parametrize(
    ("text", "code", "line_no"),
    [
        (HEAD + "nand2 g1 (y, a, b);\nendmodule", "E01", 4),
        (HEAD + "nand (y, a, b)\nendmodule", "E02", 4),
        (HEAD + "nand (y, a, b);\n", "E02", 4),
        (HEAD + "nand (y, a, b;\nendmodule", "E02", 4),
        (HEAD + "nand (y, a);\nendmodule", "E03", 4),
        (HEAD + "and (y, a, b);\nor (y, a, b);\nendmodule", "E04", 5),
        (HEAD + "and (y, a, c);\nendmodule", "E05", 4),
        (HEAD + "and (x, a, b);\nendmodule", "E06", 3),
        (HEAD + "and (y, a, y);\nendmodule", "E07", 4),
        (HEAD + "input a;\nand (y, a, b);\nendmodule", "E08", 4),
        ("module m(y);\noutput y;\nendmodule", "E09", 0),
        (HEAD + "always @(*) y = a;\nendmodule", "E10", 4),
        (HEAD + "\nreg r;\nendmodule", "E10", 5),
        (HEAD + "assign y = a & b | a;\nendmodule", "E10", 4),
        (HEAD + "assign y = ~a & b;\nendmodule", "E10", 4),
        (HEAD + "assign y = a & ~b;\nendmodule", "E10", 4),
        (HEAD + "assign y = 1'b0;\nendmodule", "E10", 4),
        (HEAD + "and (y, a, b);\nendmodule\nmodule k;\nendmodule", "E10", 6),
        ("", "E02", 1),
    ],
)
def test_errors(text, code, line_no):
    with pytest.raises(NetlistError) as e:
        parse_verilog(text)
    assert (e.value.code, e.value.line_no) == (code, line_no)


def test_command_line_reads_a_v_file(tmp_path, capsys):
    netlist = tmp_path / "c17.v"
    text = Path("benchmarks/verilog/c17.v").read_text(encoding="utf-8")
    netlist.write_text(text, encoding="utf-8")
    assert main([str(netlist)]) == 0
    assert "Collapsed faults             : 22" in capsys.readouterr().out
    assert (tmp_path / "c17.report.json").exists()
    netlist.write_text(text.replace("nand NAND2_1", "nanb NAND2_1"), encoding="utf-8")
    assert main([str(netlist)]) == 2
    assert capsys.readouterr().err.startswith("ERROR E01 line ")
