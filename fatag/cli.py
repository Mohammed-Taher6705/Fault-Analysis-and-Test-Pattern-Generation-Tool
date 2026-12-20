"""Command-line interface (spec §5.3).

    fata-g <netlist.bench> [options]

Exit codes: 0 success, 1 usage or I/O error, 2 netlist syntax error,
3 netlist semantic error. On any non-zero exit exactly one line
'ERROR <code> line <n>: <message>' goes to stderr and nothing else is written.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import NoReturn

from fatag.atpg import RANDOM_PATTERNS, run_atpg
from fatag.faults import build_fault_list, collapse
from fatag.faultsim import run_fault_simulation
from fatag.model import Circuit, Config, FaultStatus, NetlistError, Result, Vector
from fatag.parser import parse_bench
from fatag.vectors import VectorFileError, parse_vectors

# Codes for exit-1 errors. §6 only defines E01-E10 (netlist errors), so these
# are our own names; line 0 means "no particular line".
USAGE = "USAGE"  # bad command line
IO = "IO"  # a file cannot be read
VECTORS = "VECTORS"  # bad vector file content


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
    p.add_argument("netlist", type=Path, help="ISCAS .bench netlist")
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
    if args.time_limit <= 0:
        raise UsageError(USAGE, 0, "--time-limit must be greater than 0")
    netlist: Path = args.netlist
    return Config(
        netlist=netlist,
        mode=args.mode,
        vectors=args.vectors,
        out=args.out or netlist.with_suffix(".report.txt"),
        json=args.json or netlist.with_suffix(".report.json"),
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
    """Read and parse the netlist. NetlistError (exit 2/3) passes through."""
    return parse_bench(_read_text(config.netlist, "netlist"), config.netlist.stem)


def load_vectors(config: Config, circuit: Circuit) -> list[Vector]:
    """The user's vectors, or [] if --vectors was not given."""
    if config.vectors is None:
        return []
    text = _read_text(config.vectors, "vector file")
    try:
        return parse_vectors(text, len(circuit.pis))
    except VectorFileError as e:
        raise UsageError(VECTORS, e.line_no, e.message) from e


def run(config: Config, circuit: Circuit, vectors: list[Vector]) -> None:
    """TEMPORARY until the reporter (§8) exists: print statistics and results.

    Later this builds the Result and writes the report files, only after
    every step has succeeded (so no partial report on an error exit).
    """
    types = " ".join(f"{t.value}:{n}" for t, n in circuit.gate_type_counts().items())
    print(f"Netlist            : {config.netlist.name}")
    print(f"Primary inputs     : {len(circuit.pis)}")
    print(f"Primary outputs    : {len(circuit.pos)}")
    print(f"Gates              : {len(circuit.gates)}")
    print(f"Gate types         : {types}")
    print(f"Nets               : {len(circuit.nets)}")
    print(f"Lines              : {len(circuit.lines)}")
    print(f"Levels (max depth) : {circuit.depth}")
    print(f"Vectors read       : {len(vectors)}")
    print()
    print_fault_list(config, circuit)
    print()
    if config.mode == "faultsim":
        print_fault_simulation(run_fault_simulation(config, circuit, vectors))
    else:
        print_atpg(run_atpg(config, circuit, vectors, RANDOM_PATTERNS))


def percent(part: int, whole: int) -> str:
    """Two decimals, rounded half-up (§4.4); N/A when whole is 0."""
    if whole == 0:
        return "N/A"
    value = Decimal(100 * part) / Decimal(whole)
    return f"{value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)}%"


def print_fault_simulation(result: Result) -> None:
    """TEMPORARY faultsim summary until the reporter (§8) exists."""
    config = result.config
    total = len(result.evaluated.faults)
    detected = result.count(FaultStatus.DETECTED)
    fill = f"{config.fill} (seed {config.seed})" if config.fill == "random" else "zero"
    print("3. FAULT SIMULATION")
    print(f"   Vectors simulated            : {len(result.vectors)}")
    print(f"   X-fill                       : {fill}")
    print(f"   Fault dropping               : {'on' if config.drop else 'off'}")
    print(f"   Faults detected              : {detected}")
    print(f"   Not detected                 : {total - detected}")
    print(f"   Fault coverage (FC)          : {percent(detected, total)}")
    print(f"   CPU time (s)                 : {result.cpu_time:.2f}")


def print_atpg(result: Result) -> None:
    """TEMPORARY ATPG summary (report section 3) until the reporter exists."""
    config = result.config
    print("3. TEST PATTERN GENERATION")
    print(f"   Algorithm            : {result.algorithm}")
    print(f"   Seed                 : {config.seed}")
    print(f"   Backtrack limit      : {config.backtrack_limit}")
    print(f"   Time limit (s)       : {config.time_limit:g}")
    print(f"   Patterns (before compaction) : {result.patterns_before_compaction}")
    print(f"   Patterns (after compaction)  : {len(result.vectors)}")
    print(f"   Faults detected      : {result.count(FaultStatus.DETECTED)}")
    print(f"   Undetectable         : {result.count(FaultStatus.UNDETECTABLE)}")
    print(f"   Aborted              : {result.count(FaultStatus.ABORTED)}")
    print(f"   CPU time (s)         : {result.cpu_time:.2f}")


def print_fault_list(config: Config, circuit: Circuit) -> None:
    """Report section 2 (§8): both lists are always counted."""
    full = build_fault_list(circuit)
    collapsed = collapse(circuit, full)
    evaluated = "collapsed" if config.collapse == "equiv" else "uncollapsed"
    print("2. FAULT LIST")
    print(f"   Uncollapsed faults           : {len(full.faults)}")
    print(f"   Uncollapsed SA0              : {full.count(0)}")
    print(f"   Uncollapsed SA1              : {full.count(1)}")
    print("   Collapsing method            : equivalence")
    print(f"   Collapsed faults             : {len(collapsed.faults)}")
    print(f"   Collapsed SA0                : {collapsed.count(0)}")
    print(f"   Collapsed SA1                : {collapsed.count(1)}")
    print(f"   Evaluated list               : {evaluated}")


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
