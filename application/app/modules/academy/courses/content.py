"""The blocks of a lesson page: check and clean what the editor sends before it is stored or shown."""

import json
import re

import nh3
from ai_kit.errors import Rejected

CALLOUTS = ("info", "warning", "success", "error")
LIST_STYLES = ("unordered", "ordered", "checklist")
IMAGE_URL = "/academy/images/"
MAX_CHARS = 500_000
MAX_BLOCKS = 500
MAX_DEPTH = 5  # of a nested list
_TAGS = {"a", "b", "strong", "i", "em", "u", "code", "mark", "br"}
_ID = re.compile(r"[0-9a-f]{32}")


def inline(value) -> str:
    """The text of a block with only its simple formatting and safe links left."""
    return nh3.clean(_text(value), tags=_TAGS, attributes={"a": {"href"}},
                     url_schemes={"http", "https", "mailto"})


def _text(value) -> str:
    if not isinstance(value, str):
        raise Rejected("bad_content")
    return value


def _id(value) -> str:
    if not _ID.fullmatch(_text(value)):
        raise Rejected("bad_content")
    return value


def _items(items, depth: int = 0) -> list[dict]:
    if not isinstance(items, list) or depth >= MAX_DEPTH:
        raise Rejected("bad_content")
    return [{"content": inline(item.get("content", "")), "meta": {"checked": bool(item.get("meta", {}).get("checked"))},
             "items": _items(item.get("items", []), depth + 1)} for item in items]


def _data(kind: str, data: dict) -> dict | None:
    """The clean data of one block, or None for a block with nothing in it."""
    if kind == "paragraph" or kind in CALLOUTS:
        text = inline(data.get("text", ""))
        return {"text": text} if text.strip() else None
    if kind == "header":
        text, level = inline(data.get("text", "")), data.get("level")
        return {"text": text, "level": level if level in (1, 2, 3) else 2} if text.strip() else None
    if kind == "list":
        style = data.get("style") if data.get("style") in LIST_STYLES else "unordered"
        items = _items(data.get("items", []))
        return {"style": style, "meta": {}, "items": items} if items else None
    if kind == "code":
        code = _text(data.get("code", ""))
        return {"code": code} if code.strip() else None
    if kind == "image":
        url = _text(data.get("file", {}).get("url", ""))
        if not url.startswith(IMAGE_URL):
            raise Rejected("bad_content")
        return {"file": {"url": IMAGE_URL + _id(url.removeprefix(IMAGE_URL))}, "caption": inline(data.get("caption", ""))}
    if kind == "resource":
        return {"resource_id": _id(data["resource_id"])} if data.get("resource_id") else None
    if kind == "expand":
        title, text = _text(data.get("title", "")).strip(), _text(data.get("text", ""))
        return {"title": title or "More", "text": text} if title or text.strip() else None
    raise Rejected("bad_content")


def parse(raw: str) -> list[dict]:
    """The editor's JSON ({"blocks": [...]}) as clean blocks; empty text means no blocks."""
    if not raw.strip():
        return []
    if len(raw) > MAX_CHARS:
        raise Rejected("content_too_long")
    try:
        found = json.loads(raw)["blocks"]
        if not isinstance(found, list) or len(found) > MAX_BLOCKS:
            raise Rejected("bad_content")
        blocks = [{"type": block["type"], "data": _data(block["type"], block["data"])} for block in found]
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise Rejected("bad_content") from None
    return [block for block in blocks if block["data"] is not None]


def dumps(blocks: list[dict]) -> str:
    return json.dumps({"blocks": blocks}) if blocks else ""


def loads(content: str) -> list[dict]:
    """Stored content, which was cleaned when it was saved."""
    return json.loads(content)["blocks"] if content else []


def resource_ids(blocks: list[dict]) -> list[str]:
    return list(dict.fromkeys(b["data"]["resource_id"] for b in blocks if b["type"] == "resource"))


def image_ids(blocks: list[dict]) -> list[str]:
    return [b["data"]["file"]["url"].removeprefix(IMAGE_URL) for b in blocks if b["type"] == "image"]
