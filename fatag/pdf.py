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


def _page_content(lines: list[str], footer: str) -> bytes:
    top = PAGE_HEIGHT - MARGIN - FONT_SIZE
    parts = [f"BT {LINE_HEIGHT} TL {MARGIN} {top} Td".encode()]
    for line in lines:
        font = "F2" if HEADING.match(line) else "F1"  # F2 is bold
        parts.append(
            b"/%s %d Tf (%s) Tj T*" % (font.encode(), FONT_SIZE, _escape(line))
        )
    parts.append(b"ET")
    parts.append(
        b"BT /F1 8 Tf %d %d Td (%s) Tj ET" % (MARGIN, MARGIN - 10, _escape(footer))
    )
    return b"\n".join(parts)


def text_to_pdf(text: str) -> bytes:
    """The whole report as the bytes of an A4 PDF file."""
    pages = split_pages(text)
    # Objects 1-4 are fixed; page i uses object 5 + 2i, its content 6 + 2i.
    kids = " ".join(f"{5 + 2 * i} 0 R" for i in range(len(pages)))
    font = "<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode(),
        (font % "Courier").encode(),
        (font % "Courier-Bold").encode(),
    ]
    for i, lines in enumerate(pages):
        content = _page_content(lines, f"Page {i + 1} of {len(pages)}")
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
