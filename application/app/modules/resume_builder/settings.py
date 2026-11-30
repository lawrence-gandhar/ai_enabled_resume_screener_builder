from pathlib import Path

from pydantic import Field
from service_kit.config import ServiceSettings


class ResumeBuilderSettings(ServiceSettings):
    # Empty until an address is supplied: the app runs and AI jobs say what is missing.
    ollama_url: str = ""
    ollama_chat_model: str = "qwen3:4b"
    ollama_embed_model: str = "nomic-embed-text"
    ollama_timeout: int = Field(600, ge=5, le=3600)
    ollama_context_size: int = Field(8192, ge=2048, le=131072)
    shortlist_size: int = Field(10, ge=1, le=100)
    max_upload_mb: int = Field(10, ge=1, le=50)
    max_pages: int = Field(20, ge=1, le=200)
    files_dir: str = "/data/resumes"

    @property
    def files_path(self) -> Path:
        return Path(self.files_dir)

    @property
    def text_limit(self) -> int:
        """Characters of resume text that fit beside the instructions and the reply."""
        return self.ollama_context_size * 2
