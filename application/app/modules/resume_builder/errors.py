"""Resume Builder's own messages, beside the shared ones."""

from ai_kit.errors import message as shared_message

MESSAGES = {
    "nothing_read": "No details could be read from this CV. Check the file or the model, then analyze it again.",
}


def message(code: str) -> str:
    return shared_message(code, MESSAGES)
