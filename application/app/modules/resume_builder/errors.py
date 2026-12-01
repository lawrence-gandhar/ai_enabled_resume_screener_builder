"""Why something was refused or failed, with words an admin can act on."""

MESSAGES = {
    "not_pdf": "This is not a PDF file.",
    "too_large": "The file is too large.",
    "duplicate": "This file has already been uploaded.",
    "too_many_files": "Upload at most 20 files at a time.",
    "too_many_pages": "The PDF has too many pages.",
    "no_text": "No text found. Scanned pages are not supported.",
    "unreadable_pdf": "The PDF is damaged or password protected.",
    "queue_unavailable": "The job queue is unavailable. Try again.",
    "model_not_configured": "No Ollama address is set. Add OLLAMA_URL to .env and restart.",
    "model_unreachable": "Ollama cannot be reached. Check the address and that it is running.",
    "model_missing": "Ollama does not have the configured model.",
    "model_timeout": "Ollama took too long to answer.",
    "model_error": "Ollama reported an error.",
    "model_bad_reply": "The model's reply could not be understood. Try again.",
    "embedding_size": "The embedding model returns vectors of the wrong size.",
    "no_resumes": "Upload at least one resume and wait until it is ready.",
    "nothing_read": "No details could be read from this CV. Check the file or the model, then try again.",
    "no_files": "This person has no uploaded CV to read.",
    "already_read": "This CV has already been read. To read it again, delete it and upload the file.",
    "busy": "This is still being processed.",
    "internal_error": "Something went wrong. Try again.",
}


def message(code: str) -> str:
    return MESSAGES.get(code, MESSAGES["internal_error"])


class Rejected(Exception):
    """A request that cannot be carried out: a code, or messages per form field."""

    def __init__(self, code: str = "invalid", errors: dict[str, str] | None = None) -> None:
        super().__init__(code)
        self.code, self.errors = code, errors or {}
