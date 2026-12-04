"""The Academy's own wording, beside the shared messages."""

from ai_kit.errors import message as shared_message

MESSAGES = {
    "bad_title": "Give the resource a title.",
    "bad_link": "Enter a link starting with http:// or https://.",
}


def message(code: str) -> str:
    return shared_message(code, MESSAGES)
