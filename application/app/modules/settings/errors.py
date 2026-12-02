"""The Settings module's own messages, beside the shared ones."""

from ai_kit.errors import message as shared_message

MESSAGES = {
    "reload_busy": "Another Reload was saving at the same moment. Reload again.",
}


def message(code: str) -> str:
    return shared_message(code, MESSAGES)
