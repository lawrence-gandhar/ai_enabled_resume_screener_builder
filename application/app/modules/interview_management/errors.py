"""Interview Management's own wording, beside the shared messages."""

from ai_kit.errors import message as shared_message

MESSAGES = {
    "duplicate": "This file is already uploaded. Link the existing document to the requirement instead.",
    "bad_count": "Enter a whole number from 1 to 50.",
    "no_documents": "Link a vectorized document to this requirement first.",
    "not_found": "That requirement no longer exists.",
}


def message(code: str) -> str:
    return shared_message(code, MESSAGES)
