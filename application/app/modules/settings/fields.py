"""The settings an admin can change, their limits, and the check on a submitted form."""

from dataclasses import dataclass
from urllib.parse import urlsplit

from ai_kit.errors import Rejected
from ai_kit.settings import MAX_UPLOAD_MB

KEY_FIELDS = ("chat_key", "embed_key")
MAX_LENGTH = {"url": 2048, "secret": 512, "text": 200}


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    section: str  # "api", "files" or "portal"
    kind: str  # "url", "text", "secret" or "int"
    low: int | None = None
    high: int | None = None
    secret: bool = False


FIELDS = (
    Field("gateway_url", "Gateway address", "api", "url"),
    Field("chat_key", "Chat API key", "api", "secret", secret=True),
    Field("embed_key", "Embedding API key", "api", "secret", secret=True),
    Field("chat_model", "Chat model", "api", "text"),
    Field("embed_model", "Embedding model", "api", "text"),
    Field("timeout", "Timeout (seconds)", "api", "int", 5, 3600),
    Field("context_size", "Context size (tokens)", "api", "int", 2048, 131072),
    Field("analysis_concurrency", "CVs analyzed at the same time", "api", "int", 1, 32),
    Field("max_upload_mb", "Largest upload (MB)", "files", "int", 1, MAX_UPLOAD_MB),
    Field("max_pages", "Most pages in a CV", "files", "int", 1, 200),
    Field("interview_max_pages", "Most pages in interview material", "files", "int", 1, 1000),
    Field("portal_url", "Portal address", "portal", "url"),
)


def _check(field: Field, raw: str) -> str:
    """The cleaned value, or a ValueError carrying the message for the admin."""
    value = (raw or "").strip()
    if len(value) > MAX_LENGTH.get(field.kind, len(value)):
        raise ValueError(f"Use at most {MAX_LENGTH[field.kind]} characters.")
    if field.kind == "secret":
        if any(char.isspace() for char in value):
            raise ValueError("A key cannot contain spaces or line breaks. Paste it again without them.")
        return value
    if field.kind == "text":
        if not value:
            raise ValueError("Enter a name.")
        return value
    if field.kind == "url":
        address = urlsplit(value)
        if address.scheme not in ("http", "https") or not address.netloc:
            raise ValueError("Enter an address starting with http:// or https://.")
        return value.rstrip("/")
    try:
        number = int(value)
    except ValueError:
        raise ValueError("Enter a whole number.") from None
    if not field.low <= number <= field.high:
        raise ValueError(f"Enter a number from {field.low} to {field.high}.")
    return str(number)


def validate(form: dict[str, str]) -> dict[str, str]:
    """Clean every field; refuse with one message per bad field."""
    clean: dict[str, str] = {}
    errors: dict[str, str] = {}
    for field in FIELDS:
        try:
            clean[field.name] = _check(field, form.get(field.name, ""))
        except ValueError as problem:
            errors[field.name] = str(problem)
    if errors:
        raise Rejected("invalid", errors=errors)
    return clean
