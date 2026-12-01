from pathlib import Path

from ai_kit.settings import AISettings
from pydantic import Field


class InterviewSettings(AISettings):
    interview_files_dir: str = "/data/interview"
    # Study material is far longer than a CV, so MAX_PAGES does not apply to it.
    interview_max_pages: int = Field(200, ge=1, le=1000)

    @property
    def interview_files_path(self) -> Path:
        return Path(self.interview_files_dir)
