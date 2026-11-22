from pathlib import Path
from typing import Any
from zipfile import BadZipFile

import pymupdf
from pptx import Presentation
from pptx.exc import PackageNotFoundError
from pptx.enum.shapes import MSO_SHAPE_TYPE

from app.schemas.deck import DeckContent, ExtractedTable, SlideContent


class DeckParseError(RuntimeError):
    """Base error for pitch-deck parsing failures."""


class UnsupportedDocumentError(DeckParseError):
    """The provided file is not a supported PDF or PPTX document."""


class EmptyDocumentError(DeckParseError):
    """The document has no pages or extractable text and tables."""


def _validate_path(file_path: str | Path, extension: str) -> Path:
    path = Path(file_path)
    if path.suffix.lower() != extension:
        raise UnsupportedDocumentError(
            f"Expected a {extension[1:].upper()} file, got '{path.suffix or 'no extension'}'."
        )
    if not path.exists():
        raise FileNotFoundError(f"Document not found: {path}")
    if not path.is_file():
        raise DeckParseError(f"Document path is not a file: {path}")
    return path


def _metadata_values(metadata: dict[str, Any] | None) -> dict[str, str]:
    if not metadata:
        return {}
    return {
        str(key): str(value).strip()
        for key, value in metadata.items()
        if value is not None and str(value).strip()
    }


def parse_pdf(file_path: str | Path) -> DeckContent:
    path = _validate_path(file_path, ".pdf")
    try:
        document = pymupdf.open(path)
    except (pymupdf.FileDataError, RuntimeError, OSError) as exc:
        raise DeckParseError(f"Could not open PDF document '{path.name}'.") from exc

    with document:
        if document.needs_pass:
            raise DeckParseError(f"PDF document '{path.name}' is password-protected.")
        if document.page_count == 0:
            raise EmptyDocumentError(f"PDF document '{path.name}' contains no pages.")

        slides: list[SlideContent] = []
        found_content = False
        try:
            for page_number, page in enumerate(document, start=1):
                text = page.get_text("text").strip()
                tables = _extract_pdf_tables(page)
                found_content = found_content or bool(text) or bool(tables)
                slides.append(
                    SlideContent(
                        slide_number=page_number,
                        text=text,
                        tables=tables,
                    )
                )
            metadata = _metadata_values(document.metadata)
        except (RuntimeError, ValueError, pymupdf.FileDataError) as exc:
            raise DeckParseError(f"Could not extract content from PDF '{path.name}'.") from exc

    if not found_content:
        raise EmptyDocumentError(
            f"PDF document '{path.name}' has no extractable text or tables. "
            "Scanned or image-only documents are not supported."
        )
    metadata.setdefault("page_count", str(len(slides)))
    return DeckContent(
        document_name=path.name,
        file_type="pdf",
        metadata=metadata,
        slides=slides,
    )


def _extract_pdf_tables(page: pymupdf.Page) -> list[ExtractedTable]:
    if not hasattr(page, "find_tables"):
        return []
    found = page.find_tables()
    tables: list[ExtractedTable] = []
    for table in found.tables:
        rows = [[cell or "" for cell in row] for row in table.extract()]
        if rows:
            nonempty_columns = [
                column_index
                for column_index in range(max(map(len, rows)))
                if any(
                    column_index < len(row) and row[column_index].strip()
                    for row in rows
                )
            ]
            rows = [
                [row[index] if index < len(row) else "" for index in nonempty_columns]
                for row in rows
            ]
        if any(any(cell.strip() for cell in row) for row in rows):
            tables.append(ExtractedTable(rows=rows))
    return tables


def parse_pptx(file_path: str | Path) -> DeckContent:
    path = _validate_path(file_path, ".pptx")
    try:
        presentation = Presentation(str(path))
    except (PackageNotFoundError, BadZipFile, OSError, ValueError) as exc:
        raise DeckParseError(f"Could not open PPTX document '{path.name}'.") from exc

    slides: list[SlideContent] = []
    found_content = False
    try:
        for slide_number, slide in enumerate(presentation.slides, start=1):
            text_parts: list[str] = []
            tables: list[ExtractedTable] = []
            _collect_pptx_shapes(slide.shapes, text_parts, tables)

            notes_text = slide.notes_slide.notes_text_frame.text.strip()
            if notes_text:
                text_parts.append(notes_text)

            text = "\n".join(text_parts)
            found_content = found_content or bool(text.strip()) or bool(tables)
            slides.append(
                SlideContent(
                    slide_number=slide_number,
                    text=text,
                    tables=tables,
                )
            )
        metadata = _pptx_metadata(presentation)
    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as exc:
        raise DeckParseError(f"Could not extract content from PPTX '{path.name}'.") from exc

    if not slides:
        raise EmptyDocumentError(f"PPTX document '{path.name}' contains no slides.")
    if not found_content:
        raise EmptyDocumentError(
            f"PPTX document '{path.name}' has no extractable text or tables. "
            "Scanned or image-only documents are not supported."
        )
    metadata.setdefault("slide_count", str(len(slides)))
    return DeckContent(
        document_name=path.name,
        file_type="pptx",
        metadata=metadata,
        slides=slides,
    )


def _collect_pptx_shapes(
    shapes: Any,
    text_parts: list[str],
    tables: list[ExtractedTable],
) -> None:
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            _collect_pptx_shapes(shape.shapes, text_parts, tables)
        elif shape.has_table:
            rows = [
                [cell.text.strip() for cell in row.cells]
                for row in shape.table.rows
            ]
            if any(any(cell for cell in row) for row in rows):
                tables.append(ExtractedTable(rows=rows))
        elif shape.has_text_frame:
            shape_text = "\n".join(
                paragraph.text
                for paragraph in shape.text_frame.paragraphs
                if paragraph.text
            ).strip()
            if shape_text:
                text_parts.append(shape_text)


def _pptx_metadata(presentation: Presentation) -> dict[str, str]:
    properties = presentation.core_properties
    values = {
        "title": properties.title,
        "author": properties.author,
        "subject": properties.subject,
        "keywords": properties.keywords,
        "comments": properties.comments,
        "category": properties.category,
        "created": properties.created.isoformat() if properties.created else None,
        "modified": properties.modified.isoformat() if properties.modified else None,
    }
    return _metadata_values(values)


def parse_deck(file_path: str | Path) -> DeckContent:
    path = Path(file_path)
    extension = path.suffix.lower()
    if extension == ".pdf":
        return parse_pdf(path)
    if extension == ".pptx":
        return parse_pptx(path)
    raise UnsupportedDocumentError(
        f"Unsupported document extension '{path.suffix or 'none'}'. "
        "Only .pdf and .pptx are supported."
    )
