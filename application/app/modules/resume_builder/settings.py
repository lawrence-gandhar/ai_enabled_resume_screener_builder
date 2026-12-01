from pathlib import Path

from ai_kit.settings import AISettings


class ResumeBuilderSettings(AISettings):
    files_dir: str = "/data/resumes"

    @property
    def files_path(self) -> Path:
        return Path(self.files_dir)

    @property
    def text_limit(self) -> int:
        """Characters of resume text that fit beside the instructions and the reply."""
        return self.ollama_context_size * 2
