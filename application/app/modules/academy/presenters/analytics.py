"""The Admin's Analytics figures as tiles, bars and rows for their template."""

from datetime import timedelta

from ui_kit import Action, Actions, Column, Table, Tile

from app.modules.academy.admin.analytics import Analytics, Count, TopCourse
from app.modules.academy.presenters.admin import BASE, PATH as COURSES

PATH = f"{BASE}/analytics"
NO_REVIEWS = "No reviews yet"


def review_time(taken: timedelta | None) -> str:
    """An average review time in words: minutes, hours and minutes, or days and hours."""
    if taken is None:
        return NO_REVIEWS
    minutes = int(taken.total_seconds() // 60)
    days, minutes = divmod(minutes, 24 * 60)
    hours, minutes = divmod(minutes, 60)
    if days:
        parts = [f"{days} d", f"{hours} h" if hours else ""]
    elif hours:
        parts = [f"{hours} h", f"{minutes} min" if minutes else ""]
    else:
        parts = [f"{minutes} min"]
    return " ".join(part for part in parts if part)


def tiles(report: Analytics) -> list[Tile]:
    return [Tile("Courses", str(report.courses), "la-graduation-cap"),
            Tile("In the catalog", str(report.in_catalog), "la-eye", "success" if report.in_catalog else "neutral"),
            Tile("Waiting for review", str(report.waiting), "la-hourglass-half", "warning" if report.waiting else "neutral"),
            Tile("Learners", str(report.learners), "la-user-graduate"),
            Tile("Completions", str(report.completions), "la-trophy"),
            Tile("Average review time", review_time(report.average_review), "la-stopwatch")]


def bars(counts: list[Count]) -> list[dict]:
    return [{"label": count.label, "value": count.value} for count in counts]


def top_table(top: list[TopCourse]) -> Table:
    columns = [Column("title", "Course"), Column("learners", "Learners"), Column("completions", "Completions"),
               Column("actions", "")]
    rows = [{"title": c.title, "learners": c.learners, "completions": c.completions,
             "actions": Actions([Action("Open", "la-eye", href=f"{COURSES}/{c.id}")])} for c in top]
    return Table("top-courses-table", columns, rows, "No course has a learner yet.")
