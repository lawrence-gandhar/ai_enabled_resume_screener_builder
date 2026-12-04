"""The course pages as plain rows for their templates."""

from dataclasses import dataclass

from service_kit.web import when
from ui_kit import Field

from app.modules.academy.courses.service import CourseView, LessonView
from app.modules.academy.models import Course, Resource

PATH = "/academy/courses"
CREATED = "/academy/created"
STATUS = {"draft": "Draft", "published": "Published"}
CREATED_NOTICES = {"created": "Course created.", "deleted": "Course deleted."}
EDIT_NOTICES = {"saved": "Saved.", "published": "Published.", "unpublished": "Unpublished."}
FORMER = "Former staff member"


@dataclass(frozen=True)
class Row:
    title: str
    description: str
    author: str
    status: str
    lessons: int
    view: str
    edit: str
    learners: int = 0
    enrolled: bool = False
    enrol: str = ""
    rating: str = ""


def row(course: Course, lessons: int, author: str = "", learners: int = 0, enrolled: bool = False,
        rating: str = "") -> Row:
    return Row(course.title, course.description, author, STATUS[course.status], lessons, f"{PATH}/{course.id}",
               f"{PATH}/{course.id}/edit", learners, enrolled, f"{PATH}/{course.id}/enrol", rating)


def mine(courses: list[tuple[Course, int]]) -> list[Row]:
    return [row(course, count) for course, count in courses]


def catalog(courses: list[tuple[Course, int]], names: dict[str, str], learners: dict[str, int],
            enrolled: set[str], ratings: dict) -> list[Row]:
    return [row(course, count, names.get(course.owner_id, FORMER), learners.get(course.id, 0), course.id in enrolled,
                ratings[course.id].text)
            for course, count in courses]


@dataclass(frozen=True)
class LessonRow:
    number: int
    title: str
    note: str
    resource_title: str
    open: str  # the address a link resource opens, or empty
    download: str  # the download address of a file resource, or empty
    # the author's controls
    id: str
    action: str
    delete: str
    move: str
    resource_id: str


def lessons(view: CourseView) -> list[LessonRow]:
    return [_lesson(view.course, number, item) for number, item in enumerate(view.lessons, 1)]


def _lesson(course: Course, number: int, item: LessonView) -> LessonRow:
    base, resource = f"{PATH}/{course.id}/lessons/{item.lesson.id}", item.resource
    return LessonRow(number, item.lesson.title, item.lesson.note, resource.title if resource else "",
                     resource.url if resource and resource.kind == "link" else "",
                     f"/academy/resources/{resource.id}/download" if resource and resource.kind == "file" else "",
                     item.lesson.id, base, f"{base}/delete", f"{base}/move", item.lesson.resource_id)


@dataclass(frozen=True)
class Choice:
    id: str
    title: str


def choices(resources: list[Resource]) -> list[Choice]:
    return [Choice(resource.id, resource.title) for resource in resources]


def course_fields(values: dict) -> list[Field]:
    return [Field("title", "Title", "text", str(values.get("title", "")), required=True),
            Field("description", "Description", "textarea", str(values.get("description", "")))]


@dataclass(frozen=True)
class Page:
    """A course for its view and edit pages."""

    id: str
    title: str
    description: str
    author: str
    status: str
    published: bool
    created: str


def page(view: CourseView, author: str) -> Page:
    course = view.course
    return Page(course.id, course.title, course.description, author, STATUS[course.status],
                course.status == "published", when(course.created_at))
