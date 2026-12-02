"""Why something was refused or failed, with words an admin can act on."""

from collections.abc import Mapping

MESSAGES = {
    "not_pdf": "This is not a PDF file.",
    "too_large": "The file is too large.",
    "duplicate": "This file has already been uploaded.",
    "too_many_files": "Upload at most 20 files at a time.",
    "too_many_pages": "The PDF has too many pages.",
    "no_text": "No text found. Scanned pages are not supported.",
    "unreadable_pdf": "The PDF is damaged or password protected.",
    "queue_unavailable": "The job queue is unavailable. Try again.",
    "model_keys_unreadable": "The stored API keys cannot be read. Enter them again in Settings.",
    "model_not_configured": "The AI gateway is not set up. Set the gateway address and both keys in Settings.",
    "model_unreachable": "The AI gateway cannot be reached. Check the address and that it is running.",
    "model_missing": "The gateway does not offer the configured model. Start it in the portal and grant it to this user.",
    "model_unauthorized": "The gateway refused the API key. Check the key and that its user has the model.",
    "model_rate_limited": "The gateway's rate limit or quota is used up. Try again later.",
    "model_timeout": "The AI gateway took too long to answer.",
    "model_unavailable": "The AI gateway is not answering right now (it returned 502, 503 or 504).",
    "model_error": "The AI gateway reported an error.",
    "model_bad_reply": "The model's reply could not be understood. Try again.",
    "embedding_size": "The embedding model returns vectors of the wrong size.",
    "busy": "This is still being processed.",
    "internal_error": "Something went wrong. Try again.",
}


def message(code: str, extra: Mapping[str, str] | None = None) -> str:
    """A module's own wording in `extra` comes first."""
    return {**MESSAGES, **(extra or {})}.get(code, MESSAGES["internal_error"])


class Rejected(Exception):
    """A request that cannot be carried out: a code, or messages per form field."""

    def __init__(self, code: str = "invalid", errors: dict[str, str] | None = None) -> None:
        super().__init__(code)
        self.code, self.errors = code, errors or {}
