"""The Admin's Academy pages as plain rows for their templates."""

from dataclasses import dataclass
from datetime import date

from service_kit.web import when
from ui_kit import Action, Actions, Badge, Column, Field, Table, Tile

from app.modules.academy.admin.service import AdminCourse, AdminDetail, CourseFilters, Overview
from app.modules.academy.presenters.reviews import NOTICES as REVIEW_NOTICES
from app.modules.academy.reviews.service import Reviewer

BASE = "/academy/admin"
PATH = f"{BASE}/courses"
NOTICES = {**REVIEW_NOTICES, "deleted": "Course deleted.", "assigned": "Reviewer assigned.", "removed": "Reviewer removed.",
           "dates": "Availability saved."}


def filters(query: dict) -> CourseFilters:
    """The list's filters from its query string; anything unknown simply matches nothing."""
    return CourseFilters(query.get("q", "").strip(), query.get("status", ""), query.get("category", ""),
                         query.get("author", ""), query.get("waiting", "") == "1")


def options(pairs, first: str = "All") -> list[tuple[str, str]]:
    """The (value, label) options of a filter's select, led by the one that matches everything."""
    return [("", first), *pairs]


def filter_fields(shown: CourseFilters, statuses, categories, authors) -> list[Field]:
    """The list's filter as form fields; every name is the query parameter it sets."""
    return [Field("q", "Title", "search", shown.text),
            Field("status", "Status", "select", shown.status_id, options=options(statuses)),
            Field("category", "Category", "select", shown.category_id, options=options(categories)),
            Field("author", "Author", "select", shown.author_id, options=options(authors)),
            Field("waiting", "Waiting for review", "select", "1" if shown.waiting else "",
                  options=options([("1", "Waiting for review")]))]


def courses_table(courses: list[AdminCourse], filtered: bool = False) -> Table:
    columns = [Column("title", "Title"), Column("author", "Author"), Column("category", "Category"),
               Column("status", "Status"), Column("window", "Availability"), Column("lessons", "Lessons"),
               Column("learners", "Learners"), Column("rating", "Rating"), Column("actions", "")]
    rows = [{"title": item.course.title, "author": item.author, "category": item.category,
             "status": Badge(item.status.label, item.status.tone), "window": item.window, "lessons": item.lessons,
             "learners": item.learners, "rating": item.rating.text,
             "actions": Actions([Action("Open", "la-eye", href=f"{PATH}/{item.course.id}")])} for item in courses]
    return Table("courses-table", columns, rows, "No courses match." if filtered else "No courses have been created yet.")


@dataclass(frozen=True)
class Detail:
    id: str
    title: str
    author: str
    status: str
    status_tone: str
    description: str
    rating: str
    lessons: list[str]
    learners: list
    comments: list


def detail(found: AdminDetail) -> Detail:
    course = found.course
    comments = [{"name": c.name, "stars": c.stars, "comment": c.comment, "when": when(c.when)}
                for c in found.comments]
    return Detail(course.id, course.title, found.author, found.status.label, found.status.tone, course.description,
                  found.rating.text, [lesson.title for lesson in found.lessons], found.learners, comments)


@dataclass(frozen=True)
class Candidate:
    id: str
    name: str


def candidates(staff: list[tuple[str, str]], owner_id: str, assigned: list[Reviewer]) -> list[Candidate]:
    """The staff who may still be assigned: not the author and not already a reviewer."""
    taken = {owner_id, *(reviewer.id for reviewer in assigned)}
    return [Candidate(person, name) for person, name in staff if person not in taken]


def reviewer_rows(reviewers: list[Reviewer], course_id: str) -> list[dict]:
    return [{"name": reviewer.name, "remove": f"{PATH}/{course_id}/reviewers/{reviewer.id}/remove"}
            for reviewer in reviewers]


def day(value: date | None) -> str:
    return value.isoformat() if value else ""


def parse_day(text: str) -> date | None:
    """A form date: empty is no date; anything but year-month-day raises ValueError."""
    return date.fromisoformat(text) if text else None


def tiles(overview: Overview) -> list[Tile]:
    return [Tile("Courses", str(overview.courses), "la-graduation-cap"),
            Tile("Published courses", str(overview.published), "la-eye", "success" if overview.published else "neutral"),
            Tile("Learners", str(overview.learners), "la-user-graduate"),
            Tile("Completions", str(overview.completions), "la-trophy")]
