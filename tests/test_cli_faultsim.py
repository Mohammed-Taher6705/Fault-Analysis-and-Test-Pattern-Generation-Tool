"""Tests for --mode faultsim with --fill and --no-drop (spec §5.3)."""

import pytest

from fatag.cli import build_arg_parser, main, make_config
from fatag.coverage import percent
from fatag.faultsim import run_fault_simulation
from fatag.model import FaultStatus, Vector
from fatag.parser import parse_bench
from tests.c17_golden import C17_BENCH

ALL_32 = "".join(format(i, "05b") + "\n" for i in range(32))


def write(tmp_path, name, text):
    path = tmp_path / name
    path.write_text(text)
    return path


def run(argv, capsys):
    code = main([str(a) for a in argv])
    out, err = capsys.readouterr()
    return code, out, err


def value(out, key):
    """Value of a 'Key : value' line in the output."""
    for line in out.splitlines():
        if line.strip().startswith(key):
            return line.split(":", 1)[1].strip()
    raise AssertionError(f"{key!r} not in output")


def test_all_32_vectors_detect_everything(tmp_path, capsys):
    netlist = write(tmp_path, "c17.bench", C17_BENCH)
    vectors = write(tmp_path, "v.txt", ALL_32)
    code, out, err = run([netlist, "--mode", "faultsim", "--vectors", vectors], capsys)
    assert (code, err) == (0, "")
    assert value(out, "Vectors simulated") == "32"
    assert value(out, "Faults detected") == "22"
    assert value(out, "Not detected") == "0"
    assert value(out, "Fault coverage (FC)") == "100.00%"
    assert value(out, "Fault dropping") == "on"


def test_four_vectors_detect_16(tmp_path, capsys):
    netlist = write(tmp_path, "c17.bench", C17_BENCH)
    vectors = write(tmp_path, "v.txt", "00111\n10100\n01000\n00000\n")
    _, out, _ = run([netlist, "--mode", "faultsim", "--vectors", vectors], capsys)
    assert value(out, "Faults detected") == "16"
    assert value(out, "Fault coverage (FC)") == "72.73%"


def test_zero_fill_from_the_command_line(tmp_path, capsys):
    # XXXXX zero-filled is 00000, which detects 5 of the 22 c17 faults
    netlist = write(tmp_path, "c17.bench", C17_BENCH)
    vectors = write(tmp_path, "v.txt", "XXXXX\n")
    _, out, _ = run(
        [netlist, "--mode", "faultsim", "--vectors", vectors, "--fill", "zero"],
        capsys,
    )
    assert value(out, "X-fill") == "zero"
    assert value(out, "Faults detected") == "5"


def test_random_fill_same_seed_same_output(tmp_path, capsys):
    netlist = write(tmp_path, "c17.bench", C17_BENCH)
    vectors = write(tmp_path, "v.txt", "XXXXX\n" * 6)
    argv = [netlist, "--mode", "faultsim", "--vectors", vectors, "--seed", "3"]
    _, first, _ = run(argv, capsys)
    _, second, _ = run(argv, capsys)
    assert value(first, "Faults detected") == value(second, "Faults detected")
    assert value(first, "X-fill") == "random (seed 3)"


def test_no_drop_flag(tmp_path, capsys):
    netlist = write(tmp_path, "c17.bench", C17_BENCH)
    vectors = write(tmp_path, "v.txt", ALL_32)
    _, out, _ = run(
        [netlist, "--mode", "faultsim", "--vectors", vectors, "--no-drop"], capsys
    )
    assert value(out, "Fault dropping") == "off"
    assert value(out, "Faults detected") == "22"


def test_collapse_none_uses_34_faults(tmp_path, capsys):
    netlist = write(tmp_path, "c17.bench", C17_BENCH)
    vectors = write(tmp_path, "v.txt", ALL_32)
    _, out, _ = run(
        [netlist, "--mode", "faultsim", "--vectors", vectors, "--collapse", "none"],
        capsys,
    )
    assert value(out, "Faults detected") == "34"


def test_atpg_mode_prints_no_faultsim_section(tmp_path, capsys):
    _, out, _ = run([write(tmp_path, "c17.bench", C17_BENCH)], capsys)
    assert "3. FAULT SIMULATION" not in out


@pytest.mark.parametrize("drop", [True, False])
def test_result_object(tmp_path, drop):
    circuit = parse_bench(C17_BENCH, "c17")
    argv = ["c17.bench", "--mode", "faultsim", "--vectors", "v.txt"]
    config = make_config(
        build_arg_parser().parse_args(argv + ([] if drop else ["--no-drop"]))
    )
    vectors = [Vector(format(i, "05b")) for i in range(32)]
    result = run_fault_simulation(config, circuit, vectors)
    assert len(result.status) == 22
    assert result.count(FaultStatus.DETECTED) == 22
    assert result.vectors == vectors
    assert result.patterns_before_compaction == 32
    lengths = {len(hits) for hits in result.detected_by.values()}
    if drop:
        assert lengths == {1}  # only the first detecting vector
    else:
        assert max(lengths) > 1  # --no-drop keeps them all


@pytest.mark.parametrize(
    ("part", "whole", "text"),
    [(16, 22, "72.73%"), (1, 8, "12.50%"), (1, 200, "0.50%"), (0, 0, "N/A")],
)
def test_percent_rounds_half_up(part, whole, text):
    assert percent(part, whole) == text
