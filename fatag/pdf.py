"""Turn the text report into a PDF, using only the standard library.

A PDF is a list of numbered objects (pages, fonts, page contents) followed by
a table with the byte position of each one. The report is plain monospaced
text, so the built-in Courier fonts are enough and no package is needed.
"""

from __future__ import annotations

import re
import textwrap

PAGE_WIDTH, PAGE_HEIGHT = 595, 842  # A4 in points (1/72 inch)
MARGIN = 45
FONT_SIZE = 9
LINE_HEIGHT = 11
CHARS_PER_LINE = 93  # a Courier character is 0.6 x the font size wide
LINES_PER_PAGE = (PAGE_HEIGHT - 2 * MARGIN) // LINE_HEIGHT - 2  # 2 for the footer

HEADING = re.compile(r"\d\. [A-Z]|APPENDIX|  FaTA-G")


def wrap(line: str) -> list[str]:
    """Split a line that is too wide for the page; go on under its text."""
    if len(line) <= CHARS_PER_LINE:
        return [line]
    return textwrap.wrap(line, CHARS_PER_LINE, subsequent_indent=" " * 8)


def split_pages(text: str) -> list[list[str]]:
    lines = [part for line in text.splitlines() for part in wrap(line)]
    starts = range(0, len(lines), LINES_PER_PAGE)
    return [lines[i : i + LINES_PER_PAGE] for i in starts] or [[]]


def _escape(line: str) -> bytes:
    """The line as PDF string content; '?' for characters Courier lacks."""
    for char in "\\()":
        line = line.replace(char, "\\" + char)
    return line.encode("cp1252", "replace")


def _page_content(lines: list[str]) -> bytes:
    top = PAGE_HEIGHT - MARGIN - FONT_SIZE
    parts = [f"BT {LINE_HEIGHT} TL {MARGIN} {top} Td".encode()]
    for line in lines:
        font = "F2" if HEADING.match(line) else "F1"  # F2 is bold
        parts.append(
            b"/%s %d Tf (%s) Tj T*" % (font.encode(), FONT_SIZE, _escape(line))
        )
    parts.append(b"ET")
    return b"\n".join(parts)


def _footer(number: int, count: int) -> bytes:
    place = f"BT 0 g /F1 8 Tf {MARGIN} {MARGIN - 10} Td"
    return f"\n{place} (Page {number} of {count}) Tj ET".encode()


def _graph_content(curve: list[int], total: int) -> bytes:
    """A page with the coverage graph: curve[k] faults found by k vectors."""
    left, bottom, width, height = MARGIN + 35, 480, 440, 250
    last = max(len(curve) - 1, 1)

    def x(k: float) -> float:
        return left + width * k / last

    def y(part: float) -> float:
        return bottom + height * part

    def text(tx: float, ty: float, words: str, font: str = "F1") -> str:
        return f"BT /{font} {FONT_SIZE} Tf {tx:.1f} {ty:.1f} Td ({words}) Tj ET"

    title_y = PAGE_HEIGHT - MARGIN - FONT_SIZE
    parts = [text(MARGIN, title_y, "COVERAGE GRAPH", "F2")]
    parts.append(text(MARGIN, title_y - 16, "Fault coverage after each test vector"))
    for percent in (0, 25, 50, 75, 100):
        at = y(percent / 100)
        parts.append(f"0.9 G 0.5 w {left} {at:.1f} m {left + width} {at:.1f} l S")
        parts.append(text(MARGIN, at - 3, f"{percent:>3}%"))
    for k in sorted({0, last // 2, last}):
        parts.append(text(x(k) - 3 * len(str(k)), bottom - 14, str(k)))
    parts.append(text(left + width / 2 - 60, bottom - 30, "Vectors applied"))
    # A step line: coverage jumps when a vector is applied.
    steps = [f"{x(0):.1f} {y(curve[0] / total):.1f} m"]
    for k in range(1, len(curve)):
        steps.append(f"{x(k):.1f} {y(curve[k - 1] / total):.1f} l")
        steps.append(f"{x(k):.1f} {y(curve[k] / total):.1f} l")
    parts.append("0.145 0.49 0.878 RG 1.5 w 1 j " + " ".join(steps) + " S")
    return "\n".join(parts).encode()


SUMMARY_NOTE = "Summary only: the detection table and test vectors are left out."


def summary_text(text: str) -> str:
    """Sections 1 to 4 of the report, without the long tables."""
    head = text[: text.index("\n5. DETECTION TABLE")]
    return f"{head}\n{SUMMARY_NOTE}\n"


def text_to_pdf(text: str, curve: list[int] | None = None, total: int = 0) -> bytes:
    """The report as the bytes of an A4 PDF file.

    With a coverage curve (fatag.view) of `total` faults, a last page shows it.
    """
    contents = [_page_content(lines) for lines in split_pages(text)]
    if curve and total:
        contents.append(_graph_content(curve, total))
    # Objects 1-4 are fixed; page i uses object 5 + 2i, its content 6 + 2i.
    kids = " ".join(f"{5 + 2 * i} 0 R" for i in range(len(contents)))
    font = "<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(contents)} >>".encode(),
        (font % "Courier").encode(),
        (font % "Courier-Bold").encode(),
    ]
    for i, content in enumerate(contents):
        content += _footer(i + 1, len(contents))
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_WIDTH} {PAGE_HEIGHT}]"
            f" /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >>"
            f" /Contents {6 + 2 * i} 0 R >>".encode()
        )
        objects.append(
            b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content)
        )

    pdf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    positions = []
    for number, body in enumerate(objects, start=1):
        positions.append(len(pdf))
        pdf += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    table_at = len(pdf)
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for position in positions:
        pdf += b"%010d 00000 n \n" % position
    pdf += b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(objects) + 1)
    pdf += b"startxref\n%d\n%%%%EOF\n" % table_at
    return bytes(pdf)
