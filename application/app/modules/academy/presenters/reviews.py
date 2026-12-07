"""The review side of the course pages as plain rows for their templates."""

from dataclasses import dataclass

from service_kit.web import when
from ui_kit import Action, Actions, Badge, Column, Field, Table

from app.modules.academy.models import Course, CourseStatus
from app.modules.academy.presenters.courses import PATH
from app.modules.academy.reviews.service import Action as Move, Event

NOTICES = {"submit": "Submitted for review.", "withdraw": "Withdrawn from review.",
           "start_review": "Review started.", "approve": "Course approved.",
           "request_changes": "Changes requested.", "hold": "Course put on hold.",
           "resume_review": "Review resumed.", "unpublish": "Course unpublished.",
           "republish": "Course republished."}


@dataclass(frozen=True)
class ActionButton:
    key: str
    label: str


ASSIGNED = "assigned-table"


def feedback_field() -> Field:
    """The optional note to the author that goes with a move; its id is its own on every page."""
    return Field("feedback", "Feedback for the author", "textarea", id="review-feedback")


def buttons(actions: list[Move]) -> list[ActionButton]:
    return [ActionButton(action.key, action.label) for action in actions]


def assigned(found: list[tuple[Course, CourseStatus]], names: dict[str, str], former: str, empty: str) -> Table:
    """The courses a reviewer is assigned to, each with an icon that opens it."""
    columns = [Column("title", "Title"), Column("author", "Author"), Column("status", "Status"), Column("actions", "")]
    return Table(ASSIGNED, columns, [
        {"title": course.title, "author": names.get(course.owner_id, former), "status": Badge(status.label, status.tone),
         "actions": Actions([Action("Open", "la-eye", href=f"{PATH}/{course.id}")])} for course, status in found], empty)


def timeline(events: list[Event]) -> list[dict]:
    """Timeline events; the tone is the one of the status the move led to."""
    return [{"when": when(event.when), "who": event.who,
             "title": f"{event.action_label}: {event.from_label} → {event.to_label}",
             "detail": event.feedback, "tone": event.to_tone} for event in events]
