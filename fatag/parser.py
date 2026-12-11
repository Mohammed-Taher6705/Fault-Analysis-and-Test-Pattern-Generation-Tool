"""ISCAS .bench netlist parser (spec §5.1, §6).

Part 1, the tokenizer: cuts each line of a .bench file into tokens.
It knows nothing about gates or circuits; the grammar layer below it
(added in later steps) checks the token order and builds the Circuit.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass

from fatag.model import GateType, NetlistError

# ---------------------------------------------------------------------------
# Tokenizer
# ---------------------------------------------------------------------------

# One regex, three alternatives, tried left to right at the current position:
#   \s+                  whitespace: matched so we can skip it, never a token
#   (?P<name>...)        a NAME: net names and keywords, charset from §5.1
#   (?P<punct>[()=,])    one punctuation character
_TOKEN_RE = re.compile(r"\s+|(?P<name>[A-Za-z0-9_.\[\]$]+)|(?P<punct>[()=,])")

NAME = "NAME"  # token kind for words; punctuation uses its own character


@dataclass(frozen=True, slots=True)
class Token:
    kind: str  # "NAME", "(", ")", "=" or ","
    text: str  # exactly as written: net names are case-sensitive
    col: int  # 1-based column, for error messages


def logical_lines(text: str) -> Iterator[tuple[int, str]]:
    """Yield (line number, text) for each line that holds a statement.

    Line numbers count every physical line from 1, so they match what the
    user sees in an editor. Comments ('#' to end of line) are cut off and
    lines left blank are skipped.
    """
    for line_no, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("#", 1)[0]
        if line.strip():
            yield line_no, line


def tokenize(line: str, line_no: int) -> list[Token]:
    """Cut one line into tokens. A character outside the charset is E02."""
    tokens = []
    pos = 0
    while pos < len(line):
        match = _TOKEN_RE.match(line, pos)
        if match is None:
            bad = line[pos]
            raise NetlistError(
                "E02", line_no, f"unexpected character {bad!r} at column {pos + 1}"
            )
        if match.lastgroup == "name":
            tokens.append(Token(NAME, match.group(), pos + 1))
        elif match.lastgroup == "punct":
            tokens.append(Token(match.group(), match.group(), pos + 1))
        # otherwise it was whitespace: skip it
        pos = match.end()
    return tokens


# ---------------------------------------------------------------------------
# Keywords (case-insensitive, §5.1)
# ---------------------------------------------------------------------------

# Gate keywords allowed after '='. BUF is an alias for BUFF.
# GateType.INPUT is left out on purpose: 'x = INPUT(y)' is not a gate.
_GATE_KEYWORDS: dict[str, GateType] = {
    t.value: t for t in GateType if t is not GateType.INPUT
}
_GATE_KEYWORDS["BUF"] = GateType.BUFF


def gate_type(word: str) -> GateType | None:
    """Gate type for a keyword in any case ('nand', 'Buf'), or None if unknown."""
    return _GATE_KEYWORDS.get(word.upper())


def is_keyword(word: str, keyword: str) -> bool:
    """Case-insensitive keyword test, e.g. is_keyword('input', 'INPUT')."""
    return word.upper() == keyword
