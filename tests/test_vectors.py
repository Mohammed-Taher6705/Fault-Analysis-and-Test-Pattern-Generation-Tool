"""Tests for the vector file reader in fatag/vectors.py."""

import pytest

from fatag.model import Vector
from fatag.vectors import VectorFileError, parse_vectors, read_vectors

GOOD_FILE = """\
# c17 test vectors
10100
0 1 0 0 0      # spaces inside a line are ignored

1x1XX          # lower-case x is allowed
\t11111\t
"""


def test_reads_a_file_with_comments_blanks_and_spaces():
    assert parse_vectors(GOOD_FILE, 5) == [
        Vector("10100"),
        Vector("01000"),
        Vector("1X1XX"),
        Vector("11111"),
    ]


def test_windows_line_endings():
    assert parse_vectors("101\r\n010\r\n", 3) == [Vector("101"), Vector("010")]


def test_empty_file_gives_no_vectors():
    assert parse_vectors("# nothing here\n\n", 5) == []


@pytest.mark.parametrize(
    ("text", "line_no", "words"),
    [
        ("10100\n1010\n", 2, "4 bits"),  # too short
        ("10100\n\n101001\n", 3, "6 bits"),  # too long; blank line still counted
        ("10100\n10z00\n", 2, "invalid"),  # bad character
        ("1-100\n", 1, "invalid"),
    ],
)
def test_errors_name_the_line(text, line_no, words):
    with pytest.raises(VectorFileError) as err:
        parse_vectors(text, 5)
    assert err.value.line_no == line_no
    assert words in str(err.value)


def test_read_vectors_from_disk(tmp_path):
    path = tmp_path / "c17.vec"
    path.write_text(GOOD_FILE, encoding="utf-8")
    assert len(read_vectors(path, 5)) == 4
