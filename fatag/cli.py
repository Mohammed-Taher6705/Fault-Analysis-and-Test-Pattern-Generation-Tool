"""Command-line interface (spec §5.3).

    fata-g <netlist.bench> [options]

Exit codes: 0 success, 1 usage or I/O error, 2 netlist syntax error,
3 netlist semantic error. On any non-zero exit exactly one line
'ERROR <code> line <n>: <message>' goes to stderr and nothing else is written.
"""

from __future__ import annotations

import argparse
import contextlib
import math
import os
import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import NoReturn

from fatag.atpg import RANDOM_PATTERNS, run_atpg
from fatag.faultsim import run_fault_simulation
from fatag.model import Circuit, Config, NetlistError, Vector
from fatag.parser import parse_bench
from fatag.report import render
from fatag.report_json import render_json
from fatag.selfcheck import check_report
from fatag.vectors import VectorFileError, parse_vectors
from fatag.verilog import parse_verilog

# Codes for exit-1 errors. §6 only defines E01-E10 (netlist errors), so these
# are our own names; line 0 means "no particular line".
USAGE = "USAGE"  # bad command line
IO = "IO"  # a file cannot be read
VECTORS = "VECTORS"  # bad vector file content
SELFCHECK = "SELFCHECK"  # §8.3 consistency check failed: a bug, not bad input


class UsageError(Exception):
    """Exit-1 error: bad command line, unreadable file or bad vector file."""

    def __init__(self, code: str, line_no: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.line_no = line_no
        self.message = message


class _ArgumentParser(argparse.ArgumentParser):
    """argparse exits with code 2 on bad options, but §5.3 wants 1 (2 means
    a netlist syntax error), so raise instead and let main() report it."""

    def error(self, message: str) -> NoReturn:
        raise UsageError(USAGE, 0, message)


def build_arg_parser() -> argparse.ArgumentParser:
    p = _ArgumentParser(
        prog="fata-g", description="Stuck-at fault simulation and D-algorithm ATPG."
    )
    p.add_argument("netlist", type=Path, help=".bench or gate-level .v netlist")
    p.add_argument("--mode", choices=["atpg", "faultsim"], default="atpg")
    p.add_argument("--vectors", type=Path, help="vector file (§5.2)")
    p.add_argument("--out", type=Path, help="default: <netlist>.report.txt")
    p.add_argument("--json", type=Path, help="default: <netlist>.report.json")
    p.add_argument("--collapse", choices=["equiv", "none"], default="equiv")
    p.add_argument("--fill", choices=["random", "zero"], default="random")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--backtrack-limit", type=int, default=1000)
    p.add_argument("--time-limit", type=float, default=60.0, help="CPU seconds")
    p.add_argument("--no-drop", action="store_true", help="disable fault dropping")
    return p


def make_config(args: argparse.Namespace) -> Config:
    """Check option combinations and fill in the default file names."""
    if args.mode == "faultsim" and args.vectors is None:
        raise UsageError(USAGE, 0, "--mode faultsim requires --vectors")
    if args.backtrack_limit < 0:
        raise UsageError(USAGE, 0, "--backtrack-limit must be 0 or more")
    if not math.isfinite(args.time_limit) or args.time_limit <= 0:
        raise UsageError(
            USAGE, 0, "--time-limit must be a finite number greater than 0"
        )
    netlist: Path = args.netlist
    out: Path = args.out or netlist.with_suffix(".report.txt")
    json: Path = args.json or netlist.with_suffix(".report.json")
    # A report must never overwrite an input file or the other report.
    used = {netlist.resolve()}
    if args.vectors is not None:
        used.add(args.vectors.resolve())
    for option, path in (("--out", out), ("--json", json)):
        if path.resolve() in used:
            raise UsageError(
                USAGE, 0, f"{option} {str(path)!r} is already used by another file"
            )
        used.add(path.resolve())
    return Config(
        netlist=netlist,
        mode=args.mode,
        vectors=args.vectors,
        out=out,
        json=json,
        collapse=args.collapse,
        fill=args.fill,
        seed=args.seed,
        backtrack_limit=args.backtrack_limit,
        time_limit=args.time_limit,
        drop=not args.no_drop,
    )


def _read_text(path: Path, what: str) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        raise UsageError(IO, 0, f"cannot read {what} {str(path)!r}: {e}") from e


def load_netlist(config: Config) -> Circuit:
    """Read and parse the netlist: Verilog if it ends in .v, otherwise .bench.

    NetlistError (exit 2/3) passes through.
    """
    parse = parse_verilog if config.netlist.suffix.lower() == ".v" else parse_bench
    return parse(_read_text(config.netlist, "netlist"), config.netlist.stem)


def load_vectors(config: Config, circuit: Circuit) -> list[Vector]:
    """The user's vectors, or [] if --vectors was not given."""
    if config.vectors is None:
        return []
    text = _read_text(config.vectors, "vector file")
    try:
        return parse_vectors(text, len(circuit.pis))
    except VectorFileError as e:
        raise UsageError(VECTORS, e.line_no, e.message) from e


def write_reports(files: list[tuple[Path, str]]) -> None:
    """Write every report or none (§5.3: no partial report on an error exit).

    Each file goes to a temporary name next to its target first. Only when
    all of them are complete are they renamed into place with os.replace,
    which is atomic on one file system. On any error the temporaries are
    removed and no target file is created or changed.
    """
    temps: list[Path] = []
    try:
        for path, text in files:
            tmp = path.with_name(path.name + ".tmp")
            temps.append(tmp)
            tmp.write_text(text, encoding="utf-8")
        for (path, _), tmp in zip(files, temps, strict=True):
            os.replace(tmp, path)
    except OSError as e:
        for tmp in temps:
            with contextlib.suppress(OSError):
                tmp.unlink(missing_ok=True)
        raise UsageError(IO, 0, f"cannot write report: {e}") from e


def run(config: Config, circuit: Circuit, vectors: list[Vector]) -> None:
    """Run the chosen mode, then write the report (§8) and echo it to stdout."""
    if config.mode == "faultsim":
        result = run_fault_simulation(config, circuit, vectors)
    else:
        result = run_atpg(config, circuit, vectors, RANDOM_PATTERNS)
    now = datetime.now()
    text = render(result, now)
    problems = check_report(result, text)
    if problems:
        message = "report self-check failed: " + "; ".join(problems)
        raise UsageError(SELFCHECK, 0, message)
    write_reports([(config.out, text), (config.json, render_json(result, now))])
    # The files are UTF-8, but a Windows console or pipe may not be able to show
    # every character of the file name: print '?' there instead of crashing.
    encoding = sys.stdout.encoding or "utf-8"
    print(text.encode(encoding, "replace").decode(encoding), end="")


def main(argv: Sequence[str] | None = None) -> int:
    """Run the tool and return the exit code (argv defaults to sys.argv[1:])."""
    try:
        config = make_config(build_arg_parser().parse_args(argv))
        circuit = load_netlist(config)
        vectors = load_vectors(config, circuit)
        run(config, circuit, vectors)
    except NetlistError as e:
        return _fail(e.code, e.line_no, e.message, e.exit_code)
    except UsageError as e:
        return _fail(e.code, e.line_no, e.message, 1)
    return 0


def _fail(code: str, line_no: int | None, message: str, exit_code: int) -> int:
    """Print the single ERROR line to stderr and return the exit code."""
    print(f"ERROR {code} line {line_no or 0}: {message}", file=sys.stderr)
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
