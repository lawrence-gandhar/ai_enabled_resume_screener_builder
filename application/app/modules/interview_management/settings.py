from pathlib import Path
from urllib.parse import urlsplit

from ai_kit.settings import AISettings
from pydantic import Field, field_validator


class InterviewSettings(AISettings):
    interview_files_dir: str = "/data/interview"
    # Study material is far longer than a CV, so MAX_PAGES does not apply to it.
    interview_max_pages: int = Field(200, ge=1, le=1000)

    # Where participants reach the test portal; their links start with it.
    portal_url: str = "http://localhost:8001"

    @field_validator("portal_url")
    @classmethod
    def _web_address(cls, value: str) -> str:
        address = urlsplit(value.strip())
        if address.scheme not in ("http", "https") or not address.netloc:
            raise ValueError("must be an address starting with http:// or https://")
        return value.strip().rstrip("/")

    @property
    def interview_files_path(self) -> Path:
        return Path(self.interview_files_dir)
