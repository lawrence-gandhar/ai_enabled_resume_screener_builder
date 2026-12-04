"""The running tests and the staff member's own results."""

from dataclasses import dataclass

from service_kit.web import when
from ui_kit import Action, Actions, Badge, Column, Table, Tile

from app.module import AttemptView, RunningTest
from app.modules.staff_learning.presenters.dashboard import rating

RESULTS = "/staff/results"
STATES = {"submitted": "Submitted", "expired": "Time ran out"}


def plural(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


@dataclass(frozen=True)
class Offer:

    requirement_id: str
    title: str
    questions: str
    minutes: str
    attempts: int
    best: str
    assigned: bool


def test_rows(running: list[RunningTest], assigned: set[str], finished: list[AttemptView]) -> list[Offer]:
    """Assigned tests first, then the rest; each in the order the tests were given."""
    rows = []
    for test in running:
        mine = [a for a in finished if a.requirement_id == test.requirement_id and a.rating_tenths is not None]
        best = max((a.rating_tenths for a in mine), default=None)
        rows.append(Offer(test.requirement_id, test.title, plural(test.question_count, "question"),
                            f"{test.minutes} min", len(mine), rating(best), test.requirement_id in assigned))
    return sorted(rows, key=lambda row: not row.assigned)


def result_tiles(attempt: AttemptView) -> list[Tile]:
    tone = "success" if attempt.passed else "danger"
    return [Tile("Marks", f"{attempt.marks} of {attempt.total}", "la-check-double"),
            Tile("Rating", f"{rating(attempt.rating_tenths)} / 10", "la-star", tone),
            Tile("Result", "Passed" if attempt.passed else "Not passed",
                 "la-trophy" if attempt.passed else "la-times-circle", tone)]


def results_table(attempts: list[AttemptView]) -> Table:
    columns = [Column("test", "Test"), Column("attempt", "Attempt"), Column("state", "State"),
               Column("marks", "Marks"), Column("rating", "Rating"), Column("when", "Finished"),
               Column("actions", "")]
    ordered = sorted(attempts, key=lambda a: a.submitted_at or a.started_at, reverse=True)
    return Table("results-table", columns, [{
        "test": a.title, "attempt": a.number, "state": STATES.get(a.status, a.status),
        "marks": f"{a.marks} of {a.total}",
        "rating": Badge(rating(a.rating_tenths), "success" if a.passed else "danger"),
        "when": when(a.submitted_at or a.started_at),
        "actions": Actions([Action("Review", "la-eye", href=f"/staff/attempts/{a.id}/result")]),
    } for a in ordered], "You have not finished a test yet.")
