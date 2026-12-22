"""FR8: no input crashes the tool, hangs it, or uses unbounded memory.

Every run must end with exit 0 and nothing on stderr, or exit 1/2/3 with
exactly one 'ERROR ...' line on stderr (never a traceback).
"""

import random
import tracemalloc
from pathlib import Path

import pytest

from fatag.atpg import RANDOM_PATTERNS, run_atpg
from fatag.cli import main
from fatag.model import Config
from fatag.parser import read_bench

ROOT = Path(__file__).resolve().parent.parent
C17 = ROOT / "benchmarks" / "c17.bench"

# name: (netlist text, expected exit code). Odd but legal circuits must work.
EDGE_NETLISTS = {
    "pi_is_po": ("INPUT(a)\nOUTPUT(a)\n", 0),
    "single_not": ("INPUT(a)\nOUTPUT(y)\ny = NOT(a)\n", 0),
    "xor_same_input": ("INPUT(a)\nOUTPUT(y)\ny = XOR(a, a)\n", 0),
    "two_equal_gates": (
        "INPUT(a)\nINPUT(b)\nOUTPUT(y)\nOUTPUT(z)\ny = AND(a, b)\nz = AND(a, b)\n",
        0,
    ),
    "empty": ("", 3),
    "only_comment": ("# nothing here\n\n", 3),
    "one_input_and": ("INPUT(a)\nOUTPUT(y)\ny = AND(a)\n", 2),
}


def run_cli(argv, capsys) -> int:
    """Run fata-g in-process and check the FR8 stderr rule."""
    code = main([str(a) for a in argv])
    err = capsys.readouterr().err
    if code == 0:
        assert err == ""
    else:
        lines = err.splitlines()
        assert len(lines) == 1 and lines[0].startswith("ERROR "), err
    return code


@pytest.mark.parametrize("mode", ["atpg", "faultsim"])
@pytest.mark.parametrize("name", EDGE_NETLISTS)
def test_edge_netlists(name, mode, tmp_path, capsys):
    text, expected = EDGE_NETLISTS[name]
    netlist = tmp_path / "n.bench"
    netlist.write_text(text, encoding="utf-8")
    argv = [netlist, "--mode", mode, "--time-limit", "5"]
    if mode == "faultsim":
        vectors = tmp_path / "v.vec"
        vectors.write_text("", encoding="utf-8")  # 0 vectors fit any width
        argv += ["--vectors", vectors]
    assert run_cli(argv, capsys) == expected


def test_binary_files_exit_1(tmp_path, capsys):
    junk = tmp_path / "junk.bin"
    junk.write_bytes(b"\xff\xfe\x00junk")
    assert run_cli([junk], capsys) == 1
    assert run_cli([C17, "--mode", "faultsim", "--vectors", junk], capsys) == 1


def test_directory_instead_of_file_exit_1(tmp_path, capsys):
    assert run_cli([tmp_path], capsys) == 1


@pytest.mark.parametrize("value", ["0", "-1", "nan", "inf", "abc"])
def test_bad_time_limit_exit_1(value, capsys):
    assert run_cli([C17, "--time-limit", value], capsys) == 1


VECTOR_CHARS = "01xX \t#\n" * 4 + "2z-\x00\u00e9"


@pytest.mark.parametrize("seed", range(50))
def test_junk_vector_files_never_crash(seed, tmp_path, capsys):
    rng = random.Random(seed)
    text = "".join(rng.choice(VECTOR_CHARS) for _ in range(rng.randint(0, 60)))
    vectors = tmp_path / "v.vec"
    vectors.write_text(text, encoding="utf-8")
    argv = [C17, "--mode", "faultsim", "--vectors", vectors]
    argv += ["--out", tmp_path / "r.txt"]  # never write next to benchmarks/c17
    assert run_cli(argv, capsys) in (0, 1)


def test_deep_chain_has_no_recursion_error(tmp_path, capsys):
    n = 5000  # far deeper than Python's default recursion limit of 1000
    lines = ["INPUT(a0)", f"OUTPUT(a{n})"]
    lines += [f"a{i} = NOT(a{i - 1})" for i in range(1, n + 1)]
    netlist = tmp_path / "chain.bench"
    netlist.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert run_cli([netlist, "--time-limit", "10"], capsys) == 0


def test_memory_on_largest_benchmark():
    path = ROOT / "benchmarks" / "c7552.bench"
    tracemalloc.start()
    try:
        config = Config(netlist=path, time_limit=2)
        run_atpg(config, read_bench(path), [], RANDOM_PATTERNS)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 200 * 2**20, f"peak {peak / 2**20:.0f} MB"
