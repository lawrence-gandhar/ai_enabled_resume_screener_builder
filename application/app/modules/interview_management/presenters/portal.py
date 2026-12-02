"""The portal's pages as data for the shared components. Nothing here carries a correct answer."""

from ui_kit import Action, Actions, Badge, Column, QuizQuestion, Table, Tile

from app.module import RequirementInfo
from app.modules.interview_management.exams.marking import passed
from app.modules.interview_management.models import Assignment, Attempt, AttemptQuestion


def plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def rating(attempt: Attempt) -> str:
    return f"{attempt.rating_tenths / 10:.1f}"


def state(attempt: Attempt | None, can_start: bool) -> Badge:
    """Where a participant stands with one test. `can_start` says a new attempt may begin now."""
    if attempt and attempt.status == "open":
        return Badge("In progress", "warning")
    if can_start:
        return Badge("Ready", "success")
    if attempt is None:
        return Badge("Not open")
    if passed(attempt):
        return Badge(f"Passed · {rating(attempt)}", "success")
    return Badge(f"Not passed · {rating(attempt)}", "danger")


def tests_table(rows: list[tuple[Assignment, RequirementInfo, Badge]]) -> Table:
    columns = [Column("title", "Test"), Column("state", "State"), Column("actions", "")]
    return Table("tests-table", columns, [{
        "title": requirement.title, "state": badge,
        "actions": Actions([Action("Open", "la-arrow-right", href=f"/tests/{assignment.id}")]),
    } for assignment, requirement, badge in rows], "No tests are assigned to you yet.")


def questions(rows: list[AttemptQuestion], save_url: str) -> list[QuizQuestion]:
    return [QuizQuestion(row.id, number, row.text, plural(row.marks, "mark"), row.options, row.chosen, save_url)
            for number, row in enumerate(rows, 1)]


def result_tiles(attempt: Attempt) -> list[Tile]:
    tone = "success" if passed(attempt) else "danger"
    return [Tile("Marks", f"{attempt.marks} of {attempt.total}", "la-check-double"),
            Tile("Rating", f"{rating(attempt)} / 10", "la-star", tone),
            Tile("Result", "Passed" if passed(attempt) else "Not passed",
                 "la-trophy" if passed(attempt) else "la-times-circle", tone)]
