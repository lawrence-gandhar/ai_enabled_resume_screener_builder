"""A test's settings as data for the shared components."""

from ui_kit import Badge, Field

from app.modules.interview_management.exams.setup import LIMITS
from app.modules.interview_management.models import ExamSetup

LABELS = {"question_count": "Questions in each test", "minutes": "Time limit in minutes",
          "pass_rating": "Pass rating out of 10"}


def state(is_open: bool) -> Badge:
    return Badge("Open", "success") if is_open else Badge("Closed", "neutral")


def values(setup: ExamSetup) -> dict[str, str]:
    return {name: str(getattr(setup, name)) for name in LIMITS}


def fields(values: dict[str, str], errors: dict[str, str]) -> list[Field]:
    return [Field(name, LABELS[name], "number", str(values.get(name, "")), required=True,
                  error=errors.get(name, ""), help=f"From 1 to {most}.") for name, most in LIMITS.items()]


def approved_text(count: int) -> str:
    return f"{count} approved question{'' if count == 1 else 's'}"
