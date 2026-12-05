"""The course pages as plain rows for their templates."""

from dataclasses import dataclass

from service_kit.web import when
from ui_kit import Field

from app.modules.academy.categories.service import CategoryChoice
from app.modules.academy.courses.service import CourseView, LessonView
from app.modules.academy.models import Course, CourseStatus, Resource

PATH = "/academy/courses"
CREATED = "/academy/created"
CREATED_NOTICES = {"created": "Course created.", "deleted": "Course deleted."}
EDIT_NOTICES = {"saved": "Saved."}
FORMER = "Former staff member"


@dataclass(frozen=True)
class Row:
    title: str
    description: str
    author: str
    status: str
    status_tone: str
    lessons: int
    view: str
    edit: str
    category: str = ""
    learners: int = 0
    enrolled: bool = False
    enrol: str = ""
    rating: str = ""
    feedback: str = ""  # the reviewer's latest feedback, or empty


def row(course: Course, status: CourseStatus, lessons: int, author: str = "", learners: int = 0,
        enrolled: bool = False, rating: str = "", category: str = "", feedback: str = "") -> Row:
    return Row(course.title, course.description, author, status.label, status.tone, lessons, f"{PATH}/{course.id}",
               f"{PATH}/{course.id}/edit", category, learners, enrolled, f"{PATH}/{course.id}/enrol", rating, feedback)


def mine(courses: list[tuple[Course, int]], statuses: dict[str, CourseStatus], labels: dict[str, str],
         feedback: dict[str, str] | None = None) -> list[Row]:
    feedback = feedback or {}
    return [row(course, statuses[course.status_id], count, category=labels.get(course.category_id, ""),
                feedback=feedback.get(course.id, ""))
            for course, count in courses]


def catalog(courses: list[tuple[Course, int]], statuses: dict[str, CourseStatus], names: dict[str, str],
            learners: dict[str, int], enrolled: set[str], ratings: dict) -> list[Row]:
    return [row(course, statuses[course.status_id], count, names.get(course.owner_id, FORMER), learners.get(course.id, 0), course.id in enrolled,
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


def course_fields(values: dict, categories: list[CategoryChoice]) -> list[Field]:
    return [Field("title", "Title", "text", str(values.get("title", "")), required=True),
            Field("category_id", "Category", "select", str(values.get("category_id", "")), required=True,
                  options=[(choice.id, choice.label) for choice in categories]),
            Field("description", "Description", "textarea", str(values.get("description", "")))]


@dataclass(frozen=True)
class Page:
    """A course for its view and edit pages."""

    id: str
    title: str
    description: str
    author: str
    status: str
    status_tone: str
    in_catalog: bool
    created: str
    editable: bool = True  # the status lets the author change the course


def page(view: CourseView, author: str) -> Page:
    course = view.course
    return Page(course.id, course.title, course.description, author, view.status.label, view.status.tone,
                view.status.in_catalog, when(course.created_at), view.status.author_can_edit)
