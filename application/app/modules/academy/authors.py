"""Who can own a course or resource: staff members by participant ID, and the Admin, who has none."""

from app.module import ExamGateway

ADMIN = "admin"


async def names(exams: ExamGateway) -> dict[str, str]:
    """Display names by owner ID."""
    return {**dict(await exams.staff_members()), ADMIN: "Admin"}
