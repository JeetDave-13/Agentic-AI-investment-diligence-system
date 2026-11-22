from pathlib import Path

import pymupdf
import pytest
from pptx import Presentation
from pptx.util import Inches

from app.schemas.deck import DeckContent
from app.services.deck_parser import (
    DeckParseError,
    EmptyDocumentError,
    UnsupportedDocumentError,
    parse_deck,
    parse_pdf,
    parse_pptx,
)


def create_pdf(path: Path) -> Path:
    document = pymupdf.open()
    first = document.new_page()
    first.insert_text((72, 72), "Northstar raised $2.4M in seed funding.")
    second = document.new_page()
    second.insert_text((72, 72), "The company serves 120 clinics.")
    document.set_metadata({"title": "Northstar Pitch", "author": "Northstar"})
    document.save(path)
    document.close()
    return path


def create_pdf_with_table(path: Path) -> Path:
    document = pymupdf.open()
    page = document.new_page()
    x_positions = [72, 200, 320]
    y_positions = [72, 108, 144]
    for x in x_positions:
        page.draw_line((x, y_positions[0]), (x, y_positions[-1]))
    for y in y_positions:
        page.draw_line((x_positions[0], y), (x_positions[-1], y))
    cells = [
        ["Year", "Revenue"],
        ["2024", "$1M"],
    ]
    for row_index, row in enumerate(cells):
        for column_index, value in enumerate(row):
            page.insert_text(
                (x_positions[column_index] + 8, y_positions[row_index] + 24),
                value,
            )
    document.save(path)
    document.close()
    return path


def create_pptx(path: Path, include_table: bool = True) -> Path:
    presentation = Presentation()
    presentation.core_properties.title = "Northstar Pitch"
    presentation.core_properties.author = "Northstar"

    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    textbox = slide.shapes.add_textbox(
        Inches(1), Inches(1), Inches(5), Inches(1)
    )
    textbox.text = "Northstar has 120 clinic customers."

    if include_table:
        slide.shapes.add_table(
            2,
            2,
            Inches(1),
            Inches(2),
            Inches(4),
            Inches(1),
        )
        table = slide.shapes[-1].table
        table.cell(0, 0).text = "Year"
        table.cell(0, 1).text = "Revenue"
        table.cell(1, 0).text = "2024"
        table.cell(1, 1).text = "$1M"

    presentation.slides.add_slide(presentation.slide_layouts[6])
    second_slide = presentation.slides[1]
    second_slide.shapes.add_textbox(
        Inches(1), Inches(1), Inches(5), Inches(1)
    ).text = "ARR grew 80% year over year."
    presentation.save(path)
    return path


def test_parse_pdf_extracts_text_metadata_and_slide_numbers(tmp_path):
    deck = parse_pdf(create_pdf(tmp_path / "northstar.pdf"))

    assert deck.document_name == "northstar.pdf"
    assert deck.file_type == "pdf"
    assert deck.metadata["title"] == "Northstar Pitch"
    assert [slide.slide_number for slide in deck.slides] == [1, 2]
    assert deck.slides[0].text == "Northstar raised $2.4M in seed funding."
    assert deck.slides[1].text == "The company serves 120 clinics."


def test_parse_pdf_extracts_tables(tmp_path):
    deck = parse_pdf(create_pdf_with_table(tmp_path / "table.pdf"))

    assert len(deck.slides[0].tables) == 1
    assert deck.slides[0].tables[0].rows == [
        ["Year", "Revenue"],
        ["2024", "$1M"],
    ]


def test_parse_pptx_extracts_text_metadata_tables_and_slide_numbers(tmp_path):
    deck = parse_pptx(create_pptx(tmp_path / "northstar.pptx"))

    assert deck.file_type == "pptx"
    assert deck.metadata["title"] == "Northstar Pitch"
    assert [slide.slide_number for slide in deck.slides] == [1, 2]
    assert deck.slides[0].text == "Northstar has 120 clinic customers."
    assert deck.slides[1].text == "ARR grew 80% year over year."
    assert deck.slides[0].tables[0].rows == [
        ["Year", "Revenue"],
        ["2024", "$1M"],
    ]


def test_parse_pptx_extracts_grouped_text_and_speaker_notes(tmp_path):
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    group = slide.shapes.add_group_shape()
    group.shapes.add_textbox(
        Inches(1),
        Inches(1),
        Inches(5),
        Inches(1),
    ).text = "A group contains 14 active customers."
    slide.notes_slide.notes_text_frame.text = "The company was founded in 2024."
    path = tmp_path / "grouped-notes.pptx"
    presentation.save(path)

    deck = parse_pptx(path)

    assert "A group contains 14 active customers." in deck.slides[0].text
    assert "The company was founded in 2024." in deck.slides[0].text


def test_parse_deck_dispatches_supported_extensions(tmp_path):
    pdf_path = create_pdf(tmp_path / "deck.pdf")
    pptx_path = create_pptx(tmp_path / "deck.pptx", include_table=False)

    assert isinstance(parse_deck(pdf_path), DeckContent)
    assert isinstance(parse_deck(pptx_path), DeckContent)


def test_missing_file_is_reported(tmp_path):
    with pytest.raises(FileNotFoundError, match="Document not found"):
        parse_deck(tmp_path / "missing.pdf")


def test_unsupported_extension_is_reported(tmp_path):
    path = tmp_path / "deck.txt"
    path.write_text("not a deck", encoding="utf-8")

    with pytest.raises(UnsupportedDocumentError, match="Only .pdf and .pptx"):
        parse_deck(path)


def test_wrong_extension_for_specific_parser_is_reported(tmp_path):
    path = tmp_path / "deck.pptx"
    with pytest.raises(UnsupportedDocumentError, match="Expected a PDF"):
        parse_pdf(path)


def test_empty_pdf_is_reported(tmp_path):
    document = pymupdf.open()
    document.new_page()
    document.save(tmp_path / "empty.pdf")
    document.close()

    with pytest.raises(
        EmptyDocumentError,
        match="no extractable text.*Scanned or image-only",
    ):
        parse_pdf(tmp_path / "empty.pdf")


def test_image_only_pdf_is_rejected_as_unsupported_scanned_content(tmp_path):
    document = pymupdf.open()
    page = document.new_page()
    image = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 16, 16), 0)
    image.clear_with(255)
    page.insert_image(page.rect, stream=image.tobytes("png"))
    path = tmp_path / "scanned.pdf"
    document.save(path)
    document.close()

    with pytest.raises(EmptyDocumentError, match="Scanned or image-only"):
        parse_pdf(path)


def test_password_protected_pdf_is_reported(tmp_path):
    document = pymupdf.open()
    document.new_page()
    path = tmp_path / "protected.pdf"
    document.save(
        path,
        encryption=pymupdf.PDF_ENCRYPT_AES_256,
        user_pw="secret",
        owner_pw="owner",
    )
    document.close()

    with pytest.raises(DeckParseError, match="password-protected"):
        parse_pdf(path)


def test_empty_pptx_is_reported(tmp_path):
    presentation = Presentation()
    presentation.slides.add_slide(presentation.slide_layouts[6])
    path = tmp_path / "empty.pptx"
    presentation.save(path)

    with pytest.raises(EmptyDocumentError, match="no extractable text"):
        parse_pptx(path)


@pytest.mark.parametrize(
    ("extension", "parser"),
    [(".pdf", parse_pdf), (".pptx", parse_pptx)],
)
def test_invalid_document_content_is_reported(tmp_path, extension, parser):
    path = tmp_path / f"corrupt{extension}"
    path.write_bytes(b"not a valid document")

    with pytest.raises(DeckParseError, match="Could not open"):
        parser(path)
