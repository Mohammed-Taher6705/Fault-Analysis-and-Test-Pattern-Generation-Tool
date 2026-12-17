"""FR8 fuzz test: random junk must never crash the parser.

"Crash" means any exception other than NetlistError. For every input the
parser must either build a Circuit or raise NetlistError with a §6 code
(E01-E10) and a line number inside the file. Seeds are fixed, so a
failure is reproducible: the message names the kind and seed.
"""

from __future__ import annotations

import random
import re

import pytest

from fatag.cli import main
from fatag.model import Circuit, NetlistError
from fatag.parser import parse_bench
from tests.c17_golden import C17_BENCH

CODES = {f"E{i:02d}" for i in range(1, 11)}

# Characters a .bench file uses, plus some it should never contain.
NETLIST_CHARS = "abcGN0123456789_=(),# \t"
STRANGE_CHARS = "\x00\x7f;:.[]{}<>!@$%^&*+-/\\'\"`~\u00e9\u20ac\U0001f600\u200b\r"

# Tokens that look like real netlist syntax, glued together at random.
TOKENS = [
    "INPUT", "OUTPUT", "input", "DFF", "NAND", "AND", "OR", "NOR", "XOR",
    "XNOR", "NOT", "BUF", "BUFF", "NAN", "=", "(", ")", ",", "#", " ",
    "G1gat", "G2gat", "G3gat", "G10gat", "G22gat", "x", "1", "",
]  # fmt: skip


def junk_line(rng: random.Random) -> str:
    """One line of random characters, mostly netlist-like ones."""
    pool = NETLIST_CHARS * 4 + STRANGE_CHARS
    return "".join(rng.choice(pool) for _ in range(rng.randint(0, 40)))


def token_line(rng: random.Random) -> str:
    """One line of real netlist tokens in a random order."""
    return "".join(rng.choice(TOKENS) for _ in range(rng.randint(1, 12)))


def mutate_chars(text: str, rng: random.Random) -> str:
    """Delete, insert or replace a few characters of a valid netlist."""
    chars = list(text)
    for _ in range(rng.randint(1, 5)):
        pos = rng.randrange(len(chars) + 1)
        action = rng.choice(["delete", "insert", "replace"])
        if action == "delete" and pos < len(chars):
            del chars[pos]
        elif action == "insert":
            chars.insert(pos, rng.choice(NETLIST_CHARS + STRANGE_CHARS))
        elif pos < len(chars):
            chars[pos] = rng.choice(NETLIST_CHARS + STRANGE_CHARS)
    return "".join(chars)


def insert_lines(text: str, rng: random.Random) -> str:
    """Put a few junk or token lines at random places in a valid netlist."""
    lines = text.splitlines()
    for _ in range(rng.randint(1, 3)):
        make = rng.choice([junk_line, token_line])
        lines.insert(rng.randint(0, len(lines)), make(rng))
    return "\n".join(lines) + "\n"


def make_input(kind: str, seed: int) -> str:
    rng = random.Random(f"{kind}-{seed}")
    if kind == "junk":
        return "\n".join(junk_line(rng) for _ in range(rng.randint(0, 8)))
    if kind == "tokens":
        return "\n".join(token_line(rng) for _ in range(rng.randint(1, 8)))
    if kind == "chars":
        return mutate_chars(C17_BENCH, rng)
    return insert_lines(C17_BENCH, rng)


def check_parser(text: str) -> None:
    """The FR8 property: a Circuit or a well-formed NetlistError."""
    try:
        circuit = parse_bench(text, "fuzz")
    except NetlistError as e:
        assert e.code in CODES, f"bad code {e.code!r}"
        n_lines = len(text.splitlines())
        assert e.line_no is not None and 0 <= e.line_no <= n_lines, e.line_no
        assert e.message
    else:
        assert isinstance(circuit, Circuit)


KINDS = ["junk", "tokens", "chars", "lines"]
SEEDS = range(250)


@pytest.mark.parametrize("kind", KINDS)
def test_parser_never_crashes(kind):
    for seed in SEEDS:
        text = make_input(kind, seed)
        try:
            check_parser(text)
        except Exception as e:  # report which input broke it
            raise AssertionError(f"{kind} seed {seed}: {text!r}") from e


ERROR_LINE = re.compile(r"^ERROR E(0[1-9]|10) line \d+: .+\n$")


@pytest.mark.parametrize("kind", KINDS)
def test_cli_on_fuzzed_files(kind, tmp_path, capsys):
    """Through the CLI: exit 0, or exit 2/3 with exactly one ERROR line."""
    path = tmp_path / "fuzz.bench"
    for seed in range(25):
        path.write_text(make_input(kind, seed), encoding="utf-8")
        code = main([str(path)])
        out, err = capsys.readouterr()
        where = f"{kind} seed {seed}"
        if code == 0:
            assert err == "", where
        else:
            assert code in (2, 3), where
            assert ERROR_LINE.match(err), f"{where}: {err!r}"
            assert out == "", where
