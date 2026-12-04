"""The Admin's Academy pages as plain rows for their templates."""

from dataclasses import dataclass

from service_kit.web import when
from ui_kit import Tile

from app.modules.academy.admin.service import AdminCourse, AdminDetail, Overview

PATH = "/academy/admin/courses"
NOTICES = {"unpublished": "Course unpublished.", "republished": "Course republished."}
STATUS = {"draft": "Draft", "published": "Published"}
LOCKED = "Unpublished by Admin"


def status(course) -> str:
    return LOCKED if course.locked else STATUS[course.status]


@dataclass(frozen=True)
class Row:
    title: str
    author: str
    status: str
    lessons: int
    learners: int
    rating: str
    view: str
    action: str  # the POST address of Unpublish or Republish; empty for a draft
    action_label: str
    action_icon: str


def _action(course) -> tuple[str, str, str]:
    if course.locked:
        return f"{PATH}/{course.id}/republish", "Republish", "la-undo"
    if course.status == "published":
        return f"{PATH}/{course.id}/unpublish", "Unpublish", "la-eye-slash"
    return "", "", ""


def rows(courses: list[AdminCourse]) -> list[Row]:
    return [Row(item.course.title, item.author, status(item.course), item.lessons, item.learners, item.rating.text,
                f"{PATH}/{item.course.id}", *_action(item.course)) for item in courses]


@dataclass(frozen=True)
class Detail:
    id: str
    title: str
    author: str
    status: str
    description: str
    rating: str
    action: str
    action_label: str
    action_icon: str
    lessons: list[str]
    learners: list
    comments: list


def detail(found: AdminDetail) -> Detail:
    course = found.course
    comments = [{"name": c.name, "stars": c.stars, "comment": c.comment, "when": when(c.when)}
                for c in found.comments]
    return Detail(course.id, course.title, found.author, status(course), course.description, found.rating.text,
                  *_action(course), [lesson.title for lesson in found.lessons], found.learners, comments)


def tiles(overview: Overview) -> list[Tile]:
    return [Tile("Courses", str(overview.courses), "la-graduation-cap"),
            Tile("Published courses", str(overview.published), "la-eye", "success" if overview.published else "neutral"),
            Tile("Learners", str(overview.learners), "la-user-graduate"),
            Tile("Completions", str(overview.completions), "la-trophy")]
