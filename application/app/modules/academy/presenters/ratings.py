"""The rating forms, averages and comment lists as plain rows for their templates."""

from dataclasses import dataclass

from service_kit.web import when

from app.modules.academy.presenters.courses import FORMER, PATH
from app.modules.academy.ratings.service import Comment, Summary

NOTICES = {"rated": "Your rating is saved."}
STARS = (1, 2, 3, 4, 5)


@dataclass(frozen=True)
class Form:
    """A rating form, filled with the person's earlier rating when they have one."""

    action: str
    stars: int
    comment: str


@dataclass(frozen=True)
class Line:
    name: str
    stars: int
    comment: str
    when: str


@dataclass(frozen=True)
class Rated:
    """One course or resource: its average, the viewer's form (if they may rate) and the author's comments."""

    title: str
    average: str
    form: Form | None = None
    comments: list[Line] | None = None


def form(action: str, earlier) -> Form:
    return Form(action, earlier.stars if earlier else 0, earlier.comment if earlier else "")


def lines(comments: list[Comment], names: dict[str, str]) -> list[Line]:
    return [Line(names.get(c.rater_id, FORMER), c.stars, c.comment, when(c.when)) for c in comments]


def rated(title: str, summary: Summary, form: Form | None = None, comments: list[Line] | None = None) -> Rated:
    return Rated(title, summary.text, form, comments)


def course_action(course_id: str) -> str:
    return f"{PATH}/{course_id}/rate"


def resource_action(course_id: str, resource_id: str) -> str:
    return f"{PATH}/{course_id}/resources/{resource_id}/rate"
