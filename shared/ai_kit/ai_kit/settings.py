"""Settings of the model server and of uploaded documents."""

from pydantic import Field
from service_kit.config import ServiceSettings


class AISettings(ServiceSettings):
    # Empty until an address is supplied: the app runs and AI jobs say what is missing.
    ollama_url: str = ""
    ollama_chat_model: str = "qwen3:4b"
    ollama_embed_model: str = "nomic-embed-text"
    ollama_timeout: int = Field(600, ge=5, le=3600)
    ollama_context_size: int = Field(8192, ge=2048, le=131072)
    max_upload_mb: int = Field(100, ge=1, le=100)  # per file
    max_pages: int = Field(20, ge=1, le=200)
