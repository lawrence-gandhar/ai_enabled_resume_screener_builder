"""Interview Management's own wording, beside the shared messages."""

from ai_kit.errors import message as shared_message

MESSAGES = {
    "duplicate": "This file is already uploaded. Link the existing document to the requirement instead.",
}


def message(code: str) -> str:
    return shared_message(code, MESSAGES)
