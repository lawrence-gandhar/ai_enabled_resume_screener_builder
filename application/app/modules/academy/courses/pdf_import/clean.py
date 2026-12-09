"""The model's part of an import: tidy a section into blocks, and read a printed table of contents."""

import html
import json
import logging
import re
from collections.abc import Callable
from collections import Counter
from typing import Literal

from ai_kit.chunking import split
from ai_kit.errors import Rejected
from ai_kit.llm.base import LanguageModel
from pydantic import BaseModel

from app.modules.academy.courses import content
from app.modules.academy.courses.pdf_import.convert import plain_blocks
from app.modules.academy.courses.pdf_import.outline import Entry

logger = logging.getLogger(__name__)
TOLERANCE = 0.05  # of the words that may differ between the PDF's text and the model's
CONTENTS_PAGES = 10
MIN_TITLES_ON_CONTENTS_PAGE = 3
SYSTEM = (
    "You turn text taken from a PDF page by page into the blocks of a lesson page. Keep every word and the original "
    "order: do not summarise, translate, correct, shorten or add anything. Join lines that were wrapped by the page. "
    "Use header only for real headings, list for bullets or numbered steps, code for program code or commands, "
    "and info, warning, success or error only where the text itself says Note, Warning, Tip or the like. "
    "Everything else is a paragraph.")
CONTENTS_SYSTEM = (
    "The text is the first pages of a document. If it has a printed table of contents, list its entries in order, "
    "with level 1 for chapters and 2 for sections below them (3 or 4 for deeper ones), using the titles exactly as "
    "printed and without page numbers or dots. If it has no table of contents, answer with no entries.")


class CleanBlock(BaseModel):
    type: Literal["paragraph", "header", "list", "code", "info", "warning", "success", "error"]
    text: str = ""
    level: int = 2
    style: Literal["unordered", "ordered"] = "unordered"
    items: list[str] = []


class Cleaned(BaseModel):
    blocks: list[CleanBlock]


class ContentsEntry(BaseModel):
    title: str
    level: int


class ContentsReply(BaseModel):
    entries: list[ContentsEntry]


def _block(block: CleanBlock) -> dict:
    if block.type == "code":
        return {"type": "code", "data": {"code": block.text}}
    if block.type == "list":
        items = [{"content": html.escape(item), "meta": {"checked": False}, "items": []} for item in block.items]
        return {"type": "list", "data": {"style": block.style, "meta": {}, "items": items}}
    data = {"text": html.escape(block.text)}
    if block.type == "header":
        data["level"] = block.level
    return {"type": block.type, "data": data}


def _words(text: str) -> Counter:
    return Counter(re.findall(r"\w+", text.lower()))


def _text_of(blocks: list[dict]) -> str:
    return " ".join(part for block in blocks for part in _strings(block["data"]))


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            if key not in ("style", "level", "checked"):
                yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def same_words(source: str, blocks: list[dict]) -> bool:
    """Whether the blocks hold the source's words, give or take a few percent."""
    # stored text is escaped HTML: its tags are formatting, its entities are the characters the PDF had
    shown = html.unescape(re.sub(r"<[^>]*>", " ", _text_of(blocks)))
    wanted, found = _words(source), _words(shown)
    return sum(((wanted - found) + (found - wanted)).values()) <= TOLERANCE * max(sum(wanted.values()), 1)


class Cleaner:
    def __init__(self, model: LanguageModel | None, context_size: int | Callable[[], int]) -> None:
        self.model, self._size = model, context_size

    async def clean(self, title: str, text: str) -> tuple[list[dict], bool]:
        """The section as blocks, and whether the model made them; otherwise the plain conversion is kept."""
        plain = plain_blocks(text)
        if self.model is None or not plain:
            return plain, False
        try:
            found: list[dict] = []
            for piece in split(text, size=max(1500, (self._size() if callable(self._size) else self._size) // 3), overlap=0):
                reply = await self.model.generate(SYSTEM, f"Lesson: {title}\n\n{piece}", Cleaned)
                found += [_block(block) for block in reply.blocks]
            found = content.parse(json.dumps({"blocks": found}))
        except Exception as error:  # the model is optional: whatever goes wrong, the plain text stands
            if not isinstance(error, Rejected):
                logger.warning("Section could not be tidied", extra={"context": {"type": type(error).__name__}})
            return plain, False
        return (found, True) if found and same_words(text, found) else (plain, False)


async def contents_outline(model: LanguageModel | None, pages_text: list[str]) -> list[Entry]:
    """The entries of a printed table of contents, each placed on the page where its title first appears."""
    if model is None:
        return []
    try:
        reply = await model.generate(CONTENTS_SYSTEM, "\n\n".join(pages_text[:CONTENTS_PAGES]), ContentsReply)
    except Exception as error:
        logger.warning("Contents could not be read", extra={"context": {"type": type(error).__name__}})
        return []
    titles = [(entry.title.strip(), min(max(entry.level, 1), 4)) for entry in reply.entries if entry.title.strip()]
    lower = [page.lower() for page in pages_text]
    crowded = [index for index, page in enumerate(lower)
               if sum(title.lower() in page for title, _ in titles) >= MIN_TITLES_ON_CONTENTS_PAGE]
    start = max(crowded) + 1 if crowded else 0
    found = []
    for title, level in titles:
        page = next((index for index in range(start, len(lower)) if title.lower() in lower[index]), None)
        if page is not None:
            found.append(Entry(title, level, page))
    return sorted(found, key=lambda entry: entry.page)
