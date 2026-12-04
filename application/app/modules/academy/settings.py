from pathlib import Path

from ai_kit.settings import AISettings


class AcademySettings(AISettings):
    academy_files_dir: str = "/data/academy"

    @property
    def academy_files_path(self) -> Path:
        return Path(self.academy_files_dir)
