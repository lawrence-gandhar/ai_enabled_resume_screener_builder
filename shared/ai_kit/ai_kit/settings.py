"""Settings of the AI gateway and of uploaded documents."""

from pydantic import Field, SecretStr
from service_kit.config import ServiceSettings

# The largest file anyone may choose to allow. The web server's request cap is sized for it at start-up,
# because the chosen limit can be raised later without a restart.
MAX_UPLOAD_MB = 100


class AISettings(ServiceSettings):
    # Empty until an address is supplied: the app runs and AI jobs say what is missing.
    llm_url: str = ""
    # A gateway key covers one service: one for chat, one for embeddings.
    llm_chat_key: SecretStr = SecretStr("")
    llm_embed_key: SecretStr = SecretStr("")
    llm_chat_model: str = ""
    llm_embed_model: str = ""
    llm_timeout: int = Field(600, ge=5, le=3600)
    llm_context_size: int = Field(8192, ge=2048, le=131072)  # sizes prompts; not sent to the gateway
    analysis_concurrency: int = Field(2, ge=1, le=32)  # CVs analyzed at the same time
    max_upload_mb: int = Field(MAX_UPLOAD_MB, ge=1, le=MAX_UPLOAD_MB)  # per file
    max_pages: int = Field(20, ge=1, le=200)
