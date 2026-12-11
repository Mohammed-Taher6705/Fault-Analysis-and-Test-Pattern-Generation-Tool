"""Mutated-netlist tests (spec §6): break one line of a real netlist and
check the CLI reports the right code, line number and exit code.

c17 line numbers (from tests/c17_golden.py):
  1 comment, 2-6 INPUT, 7-8 OUTPUT, 9-14 gates (G10, G11, G16, G19, G22, G23)
"""

import re
from pathlib import Path

import pytest

from fatag.cli import main
from fatag.parser import read_bench
from tests.c17_golden import C17_BENCH

BENCHMARKS = Path(__file__).parent.parent / "benchmarks"


def replace_line(text, line_no, new):
    lines = text.splitlines()
    lines[line_no - 1] = new
    return "\n".join(lines) + "\n"


def run_cli(text, tmp_path, capsys):
    path = tmp_path / "mutated.bench"
    path.write_text(text)
    code = main([str(path)])
    _, err = capsys.readouterr()
    return code, err


# (code, line to change, new text, reported line, exit code)
C17_MUTATIONS = [
    ("E01", 9, "G10gat = NAN(G1gat, G3gat)", 9, 2),
    ("E02", 9, "G10gat = NAND(G1gat, G3gat", 9, 2),
    ("E03", 9, "G10gat = NAND(G1gat)", 9, 2),
    ("E04", 10, "G10gat = NAND(G3gat, G6gat)", 10, 3),
    ("E05", 11, "G16gat = NAND(G2gat, G99gat)", 11, 3),
    ("E06", 8, "OUTPUT(G99gat)", 8, 3),
    ("E07", 9, "G10gat = NAND(G1gat, G22gat)", 9, 3),
    ("E08", 3, "INPUT(G1gat)", 3, 3),
    ("E09", 7, "# OUTPUT removed", 0, 3),
    ("E10", 9, "G10gat = DFF(G1gat)", 9, 2),
]


@pytest.mark.parametrize(
    ("code", "line_no", "new", "reported", "exit_code"),
    C17_MUTATIONS,
    ids=[m[0] for m in C17_MUTATIONS],
)
def test_c17_mutation(code, line_no, new, reported, exit_code, tmp_path, capsys):
    text = replace_line(C17_BENCH, line_no, new)
    if code == "E09":
        text = replace_line(text, 8, "# OUTPUT removed")  # remove both OUTPUTs
    got_exit, err = run_cli(text, tmp_path, capsys)
    assert got_exit == exit_code
    assert err.startswith(f"ERROR {code} line {reported}: "), err
    assert err.count("\n") == 1


def test_every_code_is_covered():
    assert sorted(m[0] for m in C17_MUTATIONS) == [f"E{i:02d}" for i in range(1, 11)]


def middle_gate_line(text):
    """Line number of the gate statement in the middle of the file."""
    gate_lines = [n for n, line in enumerate(text.splitlines(), start=1) if "=" in line]
    return gate_lines[len(gate_lines) // 2]


@pytest.mark.parametrize("path", sorted(BENCHMARKS.glob("*.bench")), ids=str)
def test_unknown_gate_deep_in_a_real_benchmark(path, tmp_path, capsys):
    text = path.read_text(encoding="utf-8")
    n = middle_gate_line(text)
    original = text.splitlines()[n - 1]
    mutated = re.sub(r"=\s*\w+\(", "= FOO(", original, count=1)
    code, err = run_cli(replace_line(text, n, mutated), tmp_path, capsys)
    assert code == 2
    assert err.startswith(f"ERROR E01 line {n}: "), err


@pytest.mark.parametrize("path", sorted(BENCHMARKS.glob("*.bench")), ids=str)
def test_loop_in_a_real_benchmark(path, tmp_path, capsys):
    # Feed the output of a gate it drives back into a gate in the middle:
    # g -> h -> g is a loop (a gate with no fanout feeds itself instead).
    text = path.read_text(encoding="utf-8")
    c = read_bench(path)
    multi = [g for g in c.gates if len(g.inputs) >= 2]  # NOT/BUFF: E03 instead
    g = multi[len(multi) // 2]
    out = c.nets[g.output]
    h = c.gates[out.sinks[0][0]] if out.sinks else g
    back = c.nets[h.output].name
    original = text.splitlines()[g.line_no - 1]
    mutated = original.replace("(", f"({back}, ", 1)
    code, err = run_cli(replace_line(text, g.line_no, mutated), tmp_path, capsys)
    assert code == 3
    assert err.startswith(f"ERROR E07 line {min(g.line_no, h.line_no)}: "), err
