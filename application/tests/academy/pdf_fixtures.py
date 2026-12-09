"""PDF files for the import tests, made with WeasyPrint, which writes headings as bookmarks."""

import io

import pypdf
from weasyprint import HTML

BREAK = '<div style="page-break-after: always"></div>'


def make_pdf(html: str) -> bytes:
    return HTML(string=html).write_pdf()


def pages(*sections: str) -> str:
    """HTML with each section on its own page."""
    return BREAK.join(sections)


def reader_of(data: bytes) -> pypdf.PdfReader:
    return pypdf.PdfReader(io.BytesIO(data))
