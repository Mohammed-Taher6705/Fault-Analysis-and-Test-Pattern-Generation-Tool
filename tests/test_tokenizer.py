"""Tests for the .bench tokenizer (first part of fatag/parser.py)."""

from pathlib import Path

import pytest

from fatag.model import GateType, NetlistError
from fatag.parser import NAME, gate_type, is_keyword, logical_lines, tokenize

BENCHMARKS = Path(__file__).parent.parent / "benchmarks"


def kinds_and_texts(line):
    return [(t.kind, t.text) for t in tokenize(line, 1)]


def test_gate_line():
    assert kinds_and_texts("G10gat = NAND(G1gat, G3gat)") == [
        (NAME, "G10gat"),
        ("=", "="),
        (NAME, "NAND"),
        ("(", "("),
        (NAME, "G1gat"),
        (",", ","),
        (NAME, "G3gat"),
        (")", ")"),
    ]


def test_whitespace_is_insignificant():
    assert kinds_and_texts("G10gat=NAND(G1gat,G3gat)") == kinds_and_texts(
        "  G10gat \t=  NAND ( G1gat ,G3gat )  "
    )


def test_columns_are_one_based():
    assert [t.col for t in tokenize("a = NOT(b)", 1)] == [1, 3, 5, 8, 9, 10]


@pytest.mark.parametrize("name", ["G1gat", "N1", "22", "a_b", "x.y", "bus[3]", "$n"])
def test_net_name_charset_and_both_naming_styles(name):
    assert kinds_and_texts(f"INPUT({name})")[2] == (NAME, name)


def test_net_names_keep_their_case():
    assert kinds_and_texts("INPUT(g1)")[2] == (NAME, "g1")
    assert kinds_and_texts("INPUT(G1)")[2] == (NAME, "G1")


@pytest.mark.parametrize("bad", [";", "-", "é", "'", "{"])
def test_character_outside_charset_is_e02(bad):
    with pytest.raises(NetlistError) as err:
        tokenize(f"a = NOT(b{bad})", 7)
    assert err.value.code == "E02"
    assert err.value.line_no == 7
    assert err.value.exit_code == 2


def test_comments_and_blank_lines_are_skipped():
    text = "# header\n\nINPUT(a)   # trailing comment\n   \n\tOUTPUT(a)\n"
    assert [(n, line.strip()) for n, line in logical_lines(text)] == [
        (3, "INPUT(a)"),
        (5, "OUTPUT(a)"),
    ]


def test_windows_line_endings():
    assert [n for n, _ in logical_lines("INPUT(a)\r\n\r\nOUTPUT(a)\r\n")] == [1, 3]


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("NAND", GateType.NAND),
        ("nand", GateType.NAND),
        ("Xnor", GateType.XNOR),
        ("BUFF", GateType.BUFF),
        ("buf", GateType.BUFF),
        ("INPUT", None),
        ("DFF", None),
        ("FOO", None),
    ],
)
def test_gate_type_is_case_insensitive_with_buf_alias(word, expected):
    assert gate_type(word) is expected


def test_is_keyword():
    assert is_keyword("input", "INPUT")
    assert is_keyword("Output", "OUTPUT")
    assert not is_keyword("inputs", "INPUT")


@pytest.mark.parametrize("path", sorted(BENCHMARKS.glob("*.bench")), ids=str)
def test_every_benchmark_tokenizes(path):
    for line_no, line in logical_lines(path.read_text(encoding="utf-8")):
        assert tokenize(line, line_no)
