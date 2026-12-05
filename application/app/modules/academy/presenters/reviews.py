"""The review side of the course pages as plain rows for their templates."""

from dataclasses import dataclass

from service_kit.web import when

from app.modules.academy.models import Course, CourseStatus
from app.modules.academy.presenters.courses import PATH
from app.modules.academy.reviews.service import Action, Event

NOTICES = {"submit": "Submitted for review.", "withdraw": "Withdrawn from review.",
           "start_review": "Review started.", "approve": "Course approved.",
           "request_changes": "Changes requested.", "hold": "Course put on hold.",
           "resume_review": "Review resumed.", "unpublish": "Course unpublished.",
           "republish": "Course republished."}


@dataclass(frozen=True)
class ActionButton:
    key: str
    label: str
    needs_feedback: bool


@dataclass(frozen=True)
class AssignedRow:
    title: str
    author: str
    status: str
    status_tone: str
    view: str


def buttons(actions: list[Action]) -> list[ActionButton]:
    return [ActionButton(action.key, action.label, action.needs_feedback) for action in actions]


def assigned(found: list[tuple[Course, CourseStatus]], names: dict[str, str], former: str) -> list[AssignedRow]:
    return [AssignedRow(course.title, names.get(course.owner_id, former), status.label, status.tone,
                        f"{PATH}/{course.id}") for course, status in found]


def timeline(events: list[Event]) -> list[dict]:
    """Timeline events; the tone is the one of the status the move led to."""
    return [{"when": when(event.when), "who": event.who,
             "title": f"{event.action_label}: {event.from_label} → {event.to_label}",
             "detail": event.feedback, "tone": event.to_tone} for event in events]
