from pathlib import Path

from ai_kit.settings import AISettings


class InterviewSettings(AISettings):
    interview_files_dir: str = "/data/interview"

    @property
    def interview_files_path(self) -> Path:
        return Path(self.interview_files_dir)
