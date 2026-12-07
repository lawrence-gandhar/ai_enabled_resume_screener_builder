"""The rating forms, averages and comment lists as plain rows for their templates."""

from dataclasses import dataclass

from service_kit.web import when
from ui_kit import Column, Field, Table

from app.modules.academy.presenters.courses import FORMER, PATH
from app.modules.academy.ratings.service import Comment, Summary

NOTICES = {"rated": "Your rating is saved."}
STARS = (1, 2, 3, 4, 5)


@dataclass(frozen=True)
class Form:
    """A rating form, filled with the person's earlier rating when they have one."""

    action: str
    fields: list[Field]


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
    comments: Table | None = None


def fields(prefix: str, stars: int, comment: str) -> list[Field]:
    """Stars and comment; the prefix keeps the ids apart where several rating forms share a page."""
    chosen = [] if stars else [("", "Choose")]
    return [Field("stars", "Your rating", "select", str(stars or ""), id=f"{prefix}-stars",
                  options=[*chosen, *[(str(n), str(n)) for n in STARS]]),
            Field("comment", "Comment (optional)", "textarea", comment, id=f"{prefix}-comment")]


def form(action: str, earlier, prefix: str) -> Form:
    stars, comment = (earlier.stars, earlier.comment) if earlier else (0, "")
    return Form(action, fields(prefix, stars, comment))


def comments_table(table_id: str, shown: list[Line]) -> Table:
    columns = [Column("name", "Rated by"), Column("stars", "Stars"), Column("comment", "Comment"),
               Column("when", "When")]
    return Table(table_id, columns, [{"name": line.name, "stars": f"{line.stars} of 5", "comment": line.comment,
                                      "when": line.when} for line in shown], "No ratings yet.")


def lines(comments: list[Comment], names: dict[str, str]) -> list[Line]:
    return [Line(names.get(c.rater_id, FORMER), c.stars, c.comment, when(c.when)) for c in comments]


def rated(title: str, summary: Summary, form: Form | None = None, comments: Table | None = None) -> Rated:
    return Rated(title, summary.text, form, comments)


def course_action(course_id: str) -> str:
    return f"{PATH}/{course_id}/rate"


def resource_action(course_id: str, resource_id: str) -> str:
    return f"{PATH}/{course_id}/resources/{resource_id}/rate"
