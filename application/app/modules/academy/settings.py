from pathlib import Path

from ai_kit.settings import AISettings
from pydantic import Field


class AcademySettings(AISettings):
    academy_files_dir: str = "/data/academy"
    academy_import_max_pages: int = Field(300, ge=1, le=2000)  # of a PDF imported into a course

    @property
    def academy_files_path(self) -> Path:
        return Path(self.academy_files_dir)
