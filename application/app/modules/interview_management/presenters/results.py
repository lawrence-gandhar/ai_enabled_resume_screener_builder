"""Attempts and their answers as data for the shared components."""

from service_kit.web import when
from ui_kit import Action, Actions, AnswerReview, Badge, Column, Stacked, Table, Tile

from app.modules.interview_management.models import Attempt, AttemptQuestion, Participant
from app.modules.interview_management.presenters.portal import plural, result_tiles, state

PATH = "/interview/results"
STATES = {"open": Badge("In progress", "warning"), "submitted": Badge("Submitted", "success"),
          "expired": Badge("Time ran out", "neutral")}


def duration(seconds: int) -> str:
    return f"{seconds // 60} min {seconds % 60} s"


def results_table(rows: list[tuple[Attempt, Participant, int]], empty: str) -> Table:
    """Each attempt with its participant and the seconds it took."""
    columns = [Column("participant", "Participant"), Column("requirement", "Requirement"),
               Column("attempt", "Attempt"), Column("state", "State"), Column("marks", "Marks"),
               Column("rating", "Rating"), Column("started", "Started"), Column("taken", "Time taken"),
               Column("actions", "")]
    shown = []
    for attempt, participant, taken in rows:
        done = attempt.status != "open"
        shown.append({
            "participant": Stacked(participant.name, participant.username),
            "requirement": attempt.requirement_title, "attempt": attempt.number, "state": STATES[attempt.status],
            "marks": f"{attempt.marks} of {attempt.total}" if done else "—",
            "rating": state(attempt, False) if done else "—", "started": when(attempt.created_at),
            "taken": duration(taken) if done else "—",
            "actions": Actions([Action("View", "la-eye", href=f"{PATH}/{attempt.id}")]),
        })
    return Table("results-table", columns, shown, empty)


def tiles(attempt: Attempt, taken: int) -> list[Tile]:
    done = attempt.status != "open"
    marked = result_tiles(attempt) if done else []
    return [Tile("State", STATES[attempt.status].label, "la-flag"), *marked,
            Tile("Time taken", duration(taken) if done else "—", "la-clock")]


def answers(rows: list[AttemptQuestion]) -> list[AnswerReview]:
    return [AnswerReview(number, row.text, row.options, row.chosen, row.correct,
                         f"{row.marks if row.chosen == row.correct else 0} of {plural(row.marks, 'mark')}")
            for number, row in enumerate(rows, 1)]
