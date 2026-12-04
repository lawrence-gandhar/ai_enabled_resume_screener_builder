"""The application's settings are the sum of its modules' settings."""

from service_kit.config import ConfigError, load

from app.modules.academy.settings import AcademySettings
from app.modules.data_management.settings import DataManagementSettings
from app.modules.interview_management.settings import InterviewSettings
from app.modules.resume_builder.settings import ResumeBuilderSettings

__all__ = ["ConfigError", "Settings", "load_settings"]


class Settings(DataManagementSettings, ResumeBuilderSettings, InterviewSettings, AcademySettings):
    pass


def load_settings(**overrides) -> Settings:
    return load(Settings, **overrides)
