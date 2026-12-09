"""A PDF's text and pictures as lesson blocks, by plain rules."""

import html
import io
import re
import textwrap

from PIL import Image

MAX_IMAGES = 20
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MIN_IMAGE_SIDE = 100
MAX_TITLE_CHARS = 80
_BULLET = re.compile(r"^\s*[•\-*–·]\s+(.*)$")
_NUMBER = re.compile(r"^\s*\d{1,3}[.)]\s+(.*)$")
_PICTURES = ((b"\x89PNG", "image/png"), (b"\xff\xd8", "image/jpeg"))


def text_of(reader, first: int, last: int) -> str:
    """The text of the pages from `first` to `last`, both included."""
    pages = reader.pages[first:last + 1]
    return "\n\n".join((page.extract_text() or "") for page in pages).replace("\x00", "")


def _items(lines: list[str], pattern) -> list[dict]:
    items: list[str] = []
    for line in lines:
        found = pattern.match(line)
        if found:
            items.append(found.group(1).strip())
        else:
            items[-1] += " " + line.strip()
    return [{"content": html.escape(item), "meta": {"checked": False}, "items": []} for item in items]


def _block(lines: list[str]) -> dict:
    if all(line.startswith(("    ", "\t")) for line in lines):
        return {"type": "code", "data": {"code": textwrap.dedent("\n".join(line.replace("\t", "    ") for line in lines))}}
    for pattern, style in ((_BULLET, "unordered"), (_NUMBER, "ordered")):
        if pattern.match(lines[0]):
            return {"type": "list", "data": {"style": style, "meta": {}, "items": _items(lines, pattern)}}
    joined = " ".join(line.strip() for line in lines)
    letters = [c for c in joined if c.isalpha()]
    if (len(lines) == 1 and letters and len(joined) <= MAX_TITLE_CHARS and not joined.endswith((".", ":", ","))
            and (joined.istitle() or joined.isupper())):
        return {"type": "header", "data": {"text": html.escape(joined), "level": 3}}
    return {"type": "paragraph", "data": {"text": html.escape(joined)}}


def plain_blocks(text: str) -> list[dict]:
    """Editor blocks from extracted text: blank lines split it, wrapped lines are joined."""
    groups = (group.rstrip().split("\n") for group in re.split(r"\n\s*\n", text.replace("\r\n", "\n")) if group.strip())
    return [_block([line for line in group if line.strip()]) for group in groups]


def _kind(data: bytes) -> str:
    return next((kind for start, kind in _PICTURES if data.startswith(start)), "")


def page_images(reader, first: int, last: int) -> list[tuple[bytes, str]]:
    """The pictures worth keeping on the pages: PNG or JPEG, at least 100 pixels each way, 20 at most."""
    found: list[tuple[bytes, str]] = []
    for page in reader.pages[first:last + 1]:
        try:
            pictures = list(page.images)
        except Exception:  # a picture that cannot be decoded is left out
            continue
        for picture in pictures:
            try:
                data = picture.data
                kind = _kind(data)
                with Image.open(io.BytesIO(data)) as shown:
                    big = min(shown.size) >= MIN_IMAGE_SIDE
            except Exception:
                continue
            if kind and big and len(data) <= MAX_IMAGE_BYTES:
                found.append((data, kind))
            if len(found) >= MAX_IMAGES:
                return found
    return found
