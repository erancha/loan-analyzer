"""The text of an uploaded PDF, rebuilt line by line from where each character sits."""

import pytest

from loan_agent.adapters.pdf_text import MAX_PAGES, Glyph, lines_of, pdf_text
from loan_agent.domain.errors import UnreadablePdfError
from pdf_files import page_stream, pdf


def glyphs(text: str, right: float, middle: float = 700.0, drawn_leftwards: bool = True) -> list:
    """A run of characters 5 points wide and 10 high, with no gap between them, drawn from
    right as Hebrew is, or towards it as a number is."""
    run = []
    for index, char in enumerate(text):
        offset = index if drawn_leftwards else len(text) - 1 - index
        run.append(Glyph(char, right - 5 * (offset + 1), right - 5 * offset, middle, 10.0))
    return run


def test_a_hebrew_line_reads_right_to_left_with_its_words_letters_in_order() -> None:
    line = (
        glyphs("יתרת", 500)
        + glyphs("הקרן:", 470)
        + glyphs("118,511.28", 400, drawn_leftwards=False)
    )

    assert lines_of(line) == ["יתרת הקרן: 118,511.28"]


def test_a_character_drawn_lower_in_its_line_stays_in_the_line() -> None:
    # A comma and a final letter hang below the others, yet share the line's font box.
    line = glyphs("סילוק", 500, middle=700.0)
    line[-1] = line[-1]._replace(middle=699.0)

    assert lines_of(line) == ["סילוק"]


def test_numbers_under_hebrew_titles_read_right_to_left_as_the_titles_do() -> None:
    titles = glyphs("מסגרת", 500, middle=700) + glyphs("ביצוע", 400, middle=700)
    numbers = glyphs("2,415", 500, 680, drawn_leftwards=False) + glyphs(
        "2,396", 400, 680, drawn_leftwards=False
    )

    assert lines_of(titles + numbers) == ["מסגרת ביצוע", "2,415 2,396"]


def test_digits_joined_to_a_hebrew_word_keep_their_order() -> None:
    # Drawn from the right: the letter, the hyphen, then the number left to right.
    word = glyphs("ל-", 500) + glyphs("240", 490, drawn_leftwards=False)

    assert lines_of(word) == ["ל-240"]


def test_lines_come_top_to_bottom() -> None:
    assert lines_of(glyphs("שני", 500, middle=680) + glyphs("ראשון", 500, middle=700)) == [
        "ראשון",
        "שני",
    ]


def test_a_pdfs_text_is_its_pages_lines() -> None:
    data = pdf(page_stream((72, 700, "Balance 118,511.28"), (72, 680, "Rate 4.27%")))

    assert pdf_text(data) == "Balance 118,511.28\nRate 4.27%"


def test_pages_are_separated_by_an_empty_line() -> None:
    assert (
        pdf_text(pdf(page_stream((72, 700, "One")), page_stream((72, 700, "Two")))) == "One\n\nTwo"
    )


def test_a_file_that_is_no_pdf_is_refused() -> None:
    with pytest.raises(UnreadablePdfError) as refused:
        pdf_text(b"PK\x03\x04 a spreadsheet")
    assert refused.value.reason == "not_pdf"


def test_a_pdf_with_no_text_is_refused() -> None:
    with pytest.raises(UnreadablePdfError) as refused:
        pdf_text(pdf(b""))
    assert refused.value.reason == "no_text"


def test_a_pdf_of_too_many_pages_is_refused() -> None:
    with pytest.raises(UnreadablePdfError) as refused:
        pdf_text(pdf(*[page_stream((72, 700, "x"))] * (MAX_PAGES + 1)))
    assert refused.value.reason == "too_long"


def test_a_password_protected_pdf_is_refused() -> None:
    protected = pdf(
        page_stream((72, 700, "x")),
        trailer_extra=b"/Encrypt << /Filter /Standard /V 1 /R 2 /O (%s) /U (%s) /P -44 >> "
        b"/ID [(0123456789abcdef) (0123456789abcdef)] " % (b"o" * 32, b"u" * 32),
    )
    with pytest.raises(UnreadablePdfError) as refused:
        pdf_text(protected)
    assert refused.value.reason == "protected"
