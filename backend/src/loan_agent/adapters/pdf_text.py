"""The text of a PDF as a person reads it, rebuilt from where each character sits on its page.

A PDF stores Hebrew in the order it was drawn, so its stored text has each word's letters
reversed and a label far from its value. Here the characters of a page are grouped into lines
by height, each line's words are read right to left, and a Hebrew word's letters are put back
in order; a number or a Latin word keeps its left to right order. A page with no Hebrew reads
left to right. A row of numbers under Hebrew column titles reads right to left as the titles
do, so each number keeps its place under its title.

- pdf_text(): the text of a PDF's pages, an empty line between pages; raises UnreadablePdfError
- lines_of(): one page's lines from its characters
- Glyph: one character with its place on the page
- MAX_PAGES: the most pages a PDF may hold
"""

import re
from collections.abc import Iterable, Iterator
from typing import NamedTuple

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_raw

from loan_agent.domain.errors import UnreadablePdfError

MAX_PAGES = 40
_HEADER = b"%PDF-"
_HEBREW = re.compile(r"[\u0590-\u05FF]")
# A number or a Latin word, with the separators inside it: 1,185.88, 01/12/2039.
_LEFT_TO_RIGHT_RUN = re.compile(r"[0-9A-Za-z](?:[0-9A-Za-z.,/:]*[0-9A-Za-z])?")
# Shares of a character's height: two characters closer than the first in height share a line,
# and a gap wider than the second starts a new word.
_SAME_LINE = 0.45
_WORD_GAP = 0.18


class Glyph(NamedTuple):
    char: str
    left: float
    right: float
    middle: float
    """The height of the middle of the character's line box, in points from the page's foot."""
    height: float


def lines_of(glyphs: Iterable[Glyph]) -> list[str]:
    glyphs = list(glyphs)
    right_to_left = any(_HEBREW.match(glyph.char) for glyph in glyphs)
    rows: list[list[Glyph]] = []
    for glyph in sorted(glyphs, key=lambda g: -g.middle):
        if rows and abs(rows[-1][0].middle - glyph.middle) < _SAME_LINE * glyph.height:
            rows[-1].append(glyph)
        else:
            rows.append([glyph])
    return [_line(row, right_to_left) for row in rows]


def _line(row: list[Glyph], right_to_left: bool) -> str:
    row.sort(key=lambda g: g.left)
    words, word = [], [row[0]]
    for glyph in row[1:]:
        if glyph.left - word[-1].right > _WORD_GAP * glyph.height:
            words.append(word)
            word = [glyph]
        else:
            word.append(glyph)
    words.append(word)
    texts = ["".join(glyph.char for glyph in word) for word in words]
    if not right_to_left:
        return " ".join(texts)
    return " ".join(
        reversed([_hebrew_word(text) if _HEBREW.search(text) else text for text in texts])
    )


def _hebrew_word(left_to_right: str) -> str:
    """A word holding Hebrew, given as its characters sit from the left: its letters in reading
    order, with a number or a Latin run joined to it ("ל-240") kept in its own order."""
    return _LEFT_TO_RIGHT_RUN.sub(lambda run: run.group()[::-1], left_to_right[::-1])


def _glyphs(page: pdfium.PdfPage) -> Iterator[Glyph]:
    text = page.get_textpage()
    for index in range(text.count_chars()):
        char = text.get_text_range(index, 1)
        if not char.strip():
            continue
        # The loose box is the font's line box, alike for every character of a line, so a comma
        # or a final letter that hangs below the line stays in its row.
        left, bottom, right, top = text.get_charbox(index, loose=True)
        yield Glyph(char, left, right, (bottom + top) / 2, top - bottom)


def pdf_text(data: bytes) -> str:
    if _HEADER not in data[:1024]:
        raise UnreadablePdfError("not_pdf")
    try:
        document = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as error:
        protected = error.err_code == pdfium_raw.FPDF_ERR_PASSWORD
        raise UnreadablePdfError("protected" if protected else "not_pdf") from error
    if len(document) > MAX_PAGES:
        raise UnreadablePdfError("too_long")
    pages = ["\n".join(lines_of(_glyphs(page))) for page in document]
    if not any(pages):
        raise UnreadablePdfError("no_text")
    return "\n\n".join(page for page in pages if page)
