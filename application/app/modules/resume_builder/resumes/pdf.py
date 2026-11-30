import io
import logging

from pypdf import PdfReader

from app.modules.resume_builder.errors import Rejected

MIN_CHARACTERS = 20
logger = logging.getLogger(__name__)


def extract_text(data: bytes, max_pages: int) -> tuple[str, int]:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise Rejected("unreadable_pdf")
        pages = len(reader.pages)
        if pages > max_pages:
            raise Rejected("too_many_pages")
        text = "\n\n".join(page.extract_text() or "" for page in reader.pages)
    except Rejected:
        raise
    except Exception as error:  # a parser reading untrusted files can fail in many ways
        logger.warning("PDF could not be read", extra={"context": {"type": type(error).__name__}})
        raise Rejected("unreadable_pdf") from None
    text = text.replace("\x00", "").strip()
    if len(text) < MIN_CHARACTERS:
        raise Rejected("no_text")
    return text, pages
