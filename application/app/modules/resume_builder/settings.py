from pathlib import Path

from ai_kit.settings import AISettings
from pydantic import SecretStr


class ResumeBuilderSettings(AISettings):
    # IEMS, the company's employee system: the address and the key it gave us. Empty means Fetch profile is off.
    iems_base_url: str = ""
    iems_api_key: SecretStr = SecretStr("")

    files_dir: str = "/data/resumes"

    @property
    def files_path(self) -> Path:
        return Path(self.files_dir)

    @property
    def text_limit(self) -> int:
        """Characters of resume text that fit beside the instructions and the reply."""
        return self.llm_context_size * 2
