"""Record or verify SHA-256 checksums of the benchmark files.

Usage:
    python scripts/checksums.py write    # (re)create benchmarks/SHA256SUMS
    python scripts/checksums.py check    # verify every file against it

SHA256SUMS uses the standard "<hash>  <path>" format, so `sha256sum -c`
works on it too. Paths are relative to the benchmarks folder.
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

BENCH_DIR = Path(__file__).resolve().parent.parent / "benchmarks"
SUMS = BENCH_DIR / "SHA256SUMS"
PATTERNS = ("*.bench", "verilog/*.v")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tracked_files() -> list[Path]:
    files: list[Path] = []
    for pattern in PATTERNS:
        files += sorted(BENCH_DIR.glob(pattern))
    return files


def write() -> int:
    files = tracked_files()
    lines = [f"{sha256(f)}  {f.relative_to(BENCH_DIR).as_posix()}" for f in files]
    SUMS.write_text("\n".join(lines) + "\n", newline="\n")
    print(f"wrote {len(lines)} checksums to {SUMS}")
    return 0


def check() -> int:
    if not SUMS.exists():
        print(f"missing {SUMS}; run 'write' first", file=sys.stderr)
        return 1
    failures = 0
    listed = set()
    for row in SUMS.read_text().splitlines():
        if not row.strip():
            continue
        expected, name = row.split(maxsplit=1)
        listed.add(name)
        path = BENCH_DIR / name
        if not path.exists():
            print(f"MISSING  {name}")
            failures += 1
        elif sha256(path) != expected:
            print(f"CHANGED  {name}")
            failures += 1
        else:
            print(f"OK       {name}")
    for f in tracked_files():
        name = f.relative_to(BENCH_DIR).as_posix()
        if name not in listed:
            print(f"UNLISTED {name}")
            failures += 1
    print("all checksums match" if not failures else f"{failures} problem(s)")
    return 1 if failures else 0


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in ("write", "check"):
        print(__doc__, file=sys.stderr)
        return 1
    return write() if sys.argv[1] == "write" else check()


if __name__ == "__main__":
    sys.exit(main())
