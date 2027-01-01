"""Reads a PDF from memory into plain text and tables. Nothing is written to disk or logged."""

import re
import threading

import pymupdf

from app.models import Document

MAX_PAGES = 30
MIN_TEXT_CHARACTERS = 20

# Some PDFs store joined letters under the wrong code, so "offer" is read as "oàer" and "first" as "Õrst".
# English words never have these characters before another letter, so it is safe to put the right letters back.
JOINED_LETTERS = {"à": "ff", "Õ": "fi", "Ö": "fl", "Þ": "ffi", "ß": "ffl", "ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl"}
BROKEN_LETTERS = re.compile(r"[ÕÖÞ](?=[a-z])|(?<=[A-Za-z])[àß](?=[a-z])|[ﬀﬁﬂﬃﬄ]")

# PyMuPDF must not be used by two threads at once, and the API handles requests in threads.
PDF_LOCK = threading.Lock()

# Stop PyMuPDF printing messages about the user's file to the console.
pymupdf.TOOLS.mupdf_display_errors(False)
pymupdf.TOOLS.mupdf_display_warnings(False)


class InvalidPdfError(Exception):
    """The file is empty, damaged or not a PDF."""


class ProtectedPdfError(Exception):
    """The PDF needs a password to open."""


class TooManyPagesError(Exception):
    """The PDF is longer than we accept."""


def read_pdf(data: bytes) -> Document:
    """Turn PDF bytes into text and tables, so no other module needs to know about PDFs."""
    with PDF_LOCK:
        try:
            with pymupdf.open(stream=data, filetype="pdf") as pdf:
                check_readable(pdf)
                return extract(pdf)
        except (InvalidPdfError, ProtectedPdfError, TooManyPagesError):
            raise
        except Exception as error:  # PyMuPDF raises many different types for damaged files
            raise InvalidPdfError("The file is not a readable PDF.") from error


def check_readable(pdf: pymupdf.Document) -> None:
    """Refuse files we cannot or should not process, before doing the slow work."""
    if not pdf.is_pdf:  # PyMuPDF also opens images, SVG and HTML
        raise InvalidPdfError("The file is not a PDF.")
    if pdf.needs_pass:
        raise ProtectedPdfError("The PDF needs a password.")
    if pdf.page_count == 0:
        raise InvalidPdfError("The PDF has no pages.")
    if pdf.page_count > MAX_PAGES:
        raise TooManyPagesError(f"The PDF has more than {MAX_PAGES} pages.")


def extract(pdf: pymupdf.Document) -> Document:
    """Collect the text and tables of every page."""
    pages, tables = [], []
    for page in pdf:
        # sort=True keeps a label and its amount on one line, as the reader sees them.
        pages.append(repair_letters(page.get_text(sort=True)))
        tables.extend(ruled_tables(page))

    document = Document(pages=pages, tables=tables)
    if pdf.is_repaired and not has_text(document) and not any(page.get_images() for page in pdf):
        raise InvalidPdfError("The PDF is damaged and nothing in it could be read.")
    return document


def repair_letters(text: str) -> str:
    """Put back joined letters such as ff and fi that the PDF stored under a wrong code."""
    return BROKEN_LETTERS.sub(lambda match: JOINED_LETTERS[match.group()], text)


def ruled_tables(page: pymupdf.Page) -> list[list[list[str | None]]]:
    """Get tables drawn with lines; tables without lines are read from the text instead."""
    # use_layout=False: use only the drawn lines, not PyMuPDF's machine-learning layout model.
    found = page.find_tables(use_layout=False)
    return [[[cell and repair_letters(cell) for cell in row] for row in table.extract()] for table in found.tables] if found else []


def has_text(document: Document) -> bool:
    """Tell a real text PDF from a scan, which has pictures of text only."""
    characters = sum(len("".join(page.split())) for page in document.pages)
    return characters >= MIN_TEXT_CHARACTERS
