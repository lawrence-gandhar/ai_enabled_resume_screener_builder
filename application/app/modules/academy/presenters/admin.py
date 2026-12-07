"""The Admin's Academy pages as plain rows for their templates."""

from dataclasses import dataclass
from datetime import date

from service_kit.web import when
from ui_kit import Action, Actions, Badge, Column, Field, Table, Tile

from app.modules.academy.admin.service import AdminCourse, AdminDetail, CourseFilters, LearnerRow, Overview
from app.modules.academy.authors import ADMIN
from app.modules.academy.models import Course, CourseStatus, Lesson
from app.modules.academy.presenters import ratings as rate
from app.modules.academy.presenters.reviews import NOTICES as REVIEW_NOTICES
from app.modules.academy.reviews.service import Reviewer

BASE = "/academy/admin"
PATH = f"{BASE}/courses"
NOTICES = {**REVIEW_NOTICES, "deleted": "Course deleted.", "assigned": "Reviewer assigned.", "removed": "Reviewer removed.",
           "dates": "Availability saved.",
           "publish": "Course published.", "discard": "Changes discarded."}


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


def status_label(course: Course, status: CourseStatus) -> str:
    """The Admin's own courses are published, not approved."""
    return "Published" if course.owner_id == ADMIN and status.in_catalog else status.label


@dataclass(frozen=True)
class OwnAction:
    key: str
    label: str
    icon: str
    tone: str = "btn-light"


def own_actions(course: Course, status: CourseStatus, draft: Course | None) -> list[OwnAction]:
    """The header buttons of an Admin course; a staff member's course has none."""
    if course.owner_id != ADMIN:
        return []
    found = [OwnAction("edit", "Edit", "la-pen")]
    if draft is not None or not status.in_catalog:
        found.append(OwnAction("publish", "Publish", "la-upload", "btn-primary"))
    if status.in_catalog:
        found.append(OwnAction("unpublish", "Unpublish", "la-eye-slash"))
    if draft is not None:
        found.append(OwnAction("discard", "Discard changes", "la-undo"))
    return found


def version_line(course: Course, draft: Course | None) -> str:
    if course.owner_id != ADMIN:
        return ""
    if not course.version:
        return "Never published."
    return f"Version {course.version}" + (f". Changes for version {course.version + 1} are waiting to be published."
                                          if draft is not None else "")


def courses_table(courses: list[AdminCourse], filtered: bool = False) -> Table:
    columns = [Column("title", "Title"), Column("author", "Author"), Column("category", "Category"),
               Column("status", "Status"), Column("window", "Availability"), Column("lessons", "Lessons"),
               Column("learners", "Learners"), Column("rating", "Rating"), Column("actions", "")]
    rows = [{"title": item.course.title, "author": item.author, "category": item.category,
             "status": Badge(status_label(item.course, item.status), item.status.tone), "window": item.window, "lessons": item.lessons,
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
    lessons: Table
    learners: Table
    comments: Table


def learners_table(rows: list[LearnerRow]) -> Table:
    columns = [Column("name", "Name"), Column("state", "State"), Column("progress", "Progress")]
    return Table("learners-table", columns, [{"name": row.name, "state": Badge(row.state),
                                              "progress": f"{row.done} of {row.total}"} for row in rows],
                 "Nobody has enrolled yet.")


def lessons_table(lessons: list[Lesson]) -> Table:
    columns = [Column("number", "#"), Column("title", "Lesson")]
    return Table("admin-lessons-table", columns, [{"number": number, "title": lesson.title}
                                                  for number, lesson in enumerate(lessons, 1)],
                 "This course has no lessons yet.")


def detail(found: AdminDetail) -> Detail:
    course = found.course
    comments = rate.comments_table("ratings-table", [rate.Line(c.name, c.stars, c.comment, when(c.when))
                                                     for c in found.comments])
    return Detail(course.id, course.title, found.author, status_label(course, found.status), found.status.tone, course.description,
                  found.rating.text, lessons_table(found.lessons), learners_table(found.learners), comments)


REVIEWERS = "reviewers-table"


def reviewers_table(reviewers: list[Reviewer], course_id: str) -> Table:
    """The assigned reviewers, each with an icon that removes them."""
    columns = [Column("name", "Reviewer"), Column("actions", "")]
    return Table(REVIEWERS, columns, [
        {"name": reviewer.name,
         "actions": Actions([Action("Remove", "la-user-minus", post=f"{PATH}/{course_id}/reviewers/{reviewer.id}/remove",
                                    target=f"#{REVIEWERS}", confirm="Remove this reviewer?")])}
        for reviewer in reviewers], "No reviewers are assigned.")


def reviewer_field(staff: list[tuple[str, str]], owner_id: str, assigned: list[Reviewer]) -> Field | None:
    """The select of the staff who may still be assigned: not the author and not already a reviewer."""
    taken = {owner_id, *(reviewer.id for reviewer in assigned)}
    people = [(person, name) for person, name in staff if person not in taken]
    return Field("reviewer_id", "Reviewer", "select", options=people) if people else None


def date_fields(starts_on: date | None, ends_on: date | None) -> list[Field]:
    return [Field("starts_on", "Starts on", "date", day(starts_on)), Field("ends_on", "Ends on", "date", day(ends_on))]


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
