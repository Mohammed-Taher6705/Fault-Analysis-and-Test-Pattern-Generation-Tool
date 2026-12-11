"""Convert ISCAS'85 gate-level Verilog netlists to ISCAS .bench format.

Usage:
    python scripts/v2bench.py benchmarks/verilog --outdir benchmarks

Pass .v files or folders (every .v file in a folder is converted).

Handles only the primitive-gate subset used by the ISCAS'85 netlists:
module/input/output/wire declarations and and/or/nand/nor/xor/xnor/not/buf
instances. Anything else stops the conversion with an error.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

GATES = {
    "and": "AND",
    "or": "OR",
    "nand": "NAND",
    "nor": "NOR",
    "xor": "XOR",
    "xnor": "XNOR",
    "not": "NOT",
    "buf": "BUFF",
}
INSTANCE = re.compile(r"^(\w+)\s*(?:\w+\s*)?\((.*)\)$", re.S)


def split_names(text: str) -> list[str]:
    return [n.strip() for n in text.split(",") if n.strip()]


def convert(src: Path) -> str:
    text = re.sub(r"//[^\n]*", "", src.read_text())
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    inputs: list[str] = []
    outputs: list[str] = []
    gates: list[str] = []
    for stmt in text.split(";"):
        stmt = " ".join(stmt.split())
        if not stmt or stmt == "endmodule":
            continue
        if stmt.startswith("endmodule"):
            stmt = stmt[len("endmodule") :].strip()
            if not stmt:
                continue
        word = stmt.split()[0]
        if word == "module" or word == "wire":
            continue
        if word == "input":
            inputs += split_names(stmt[len("input") :])
        elif word == "output":
            outputs += split_names(stmt[len("output") :])
        elif word in GATES:
            m = INSTANCE.match(stmt)
            if not m:
                raise ValueError(f"{src.name}: cannot parse '{stmt}'")
            pins = split_names(m.group(2))
            out, ins = pins[0], pins[1:]
            gates.append(f"{out} = {GATES[word]}({', '.join(ins)})")
        else:
            raise ValueError(f"{src.name}: unsupported statement '{stmt[:60]}'")

    lines = [
        f"# {src.stem}",
        f"# converted from {src.name} by scripts/v2bench.py",
        f"# {len(inputs)} inputs, {len(outputs)} outputs, {len(gates)} gates",
        "",
    ]
    lines += [f"INPUT({n})" for n in inputs]
    lines.append("")
    lines += [f"OUTPUT({n})" for n in outputs]
    lines.append("")
    lines += gates
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("paths", nargs="+", type=Path, help=".v files or folders")
    ap.add_argument("--outdir", type=Path, default=Path("benchmarks"))
    args = ap.parse_args()
    args.outdir.mkdir(parents=True, exist_ok=True)
    files: list[Path] = []
    for p in args.paths:
        files += sorted(p.glob("*.v")) if p.is_dir() else [p]
    if not files:
        print("no .v files found", file=sys.stderr)
        return 1
    for src in files:
        dst = args.outdir / f"{src.stem}.bench"
        dst.write_text(convert(src), newline="\n")
        print(f"{src.name} -> {dst}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
