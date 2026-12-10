"""Vector file reader (spec §5.2).

Format: one vector per line, one character per PI in declared INPUT order.
Characters are 0, 1, x or X. Whitespace inside a line is ignored, '#'
starts a comment, and blank or comment-only lines are skipped.
"""

from __future__ import annotations

from pathlib import Path

from fatag.model import Vector


class VectorFileError(Exception):
    """Bad vector file. The CLI reports it as a usage/I-O error (exit 1)."""

    def __init__(self, line_no: int, message: str) -> None:
        super().__init__(f"line {line_no}: {message}")
        self.line_no = line_no
        self.message = message


def parse_vectors(text: str, n_pis: int) -> list[Vector]:
    """Turn the text of a vector file into Vectors, checking every line."""
    vectors = []
    for line_no, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("#", 1)[0]  # drop the comment, if any
        bits = "".join(line.split()).upper()  # drop all whitespace; x -> X
        if not bits:
            continue  # blank or comment-only line
        bad = sorted(set(bits) - {"0", "1", "X"})
        if bad:
            raise VectorFileError(line_no, f"invalid character(s) {bad}")
        if len(bits) != n_pis:
            raise VectorFileError(
                line_no, f"vector has {len(bits)} bits, circuit has {n_pis} PIs"
            )
        vectors.append(Vector(bits))
    return vectors


def read_vectors(path: Path, n_pis: int) -> list[Vector]:
    """Read and check a vector file from disk."""
    return parse_vectors(path.read_text(encoding="utf-8"), n_pis)
