"""The Settings module's own messages, beside the shared ones."""

from ai_kit.errors import message as shared_message

MESSAGES = {
    "reload_busy": "Another Reload was saving at the same moment. Reload again.",
    "model_not_configured": "The AI gateway is not set up. Enter the gateway address and both keys, then Save.",
}


def message(code: str) -> str:
    return shared_message(code, MESSAGES)
