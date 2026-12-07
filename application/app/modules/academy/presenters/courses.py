"""The course pages as plain rows for their templates."""

from dataclasses import dataclass

from service_kit.web import when
from ui_kit import Action, Actions, Badge, Column, Field, Stacked, Table

from app.modules.academy.categories.service import CategoryChoice
from app.modules.academy.courses.service import CourseView, LessonView, frozen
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


def created_table(rows: list[Row], empty: str) -> Table:
    """The author's courses: the status as a badge, the latest feedback beside it."""
    columns = [Column("title", "Title"), Column("category", "Category"), Column("status", "Status"),
               Column("feedback", "Latest feedback"), Column("lessons", "Lessons"), Column("actions", "")]
    return Table("created-courses-table", columns, [
        {"title": r.title, "category": r.category, "status": Badge(r.status, r.status_tone), "feedback": r.feedback,
         "lessons": r.lessons, "actions": Actions([Action("Open", "la-pen", href=r.edit),
                                                   Action("View", "la-eye", href=r.view)])} for r in rows], empty)


def catalog(courses: list[tuple[Course, int]], statuses: dict[str, CourseStatus], names: dict[str, str],
            learners: dict[str, int], enrolled: set[str], ratings: dict) -> list[Row]:
    return [row(course, statuses[course.status_id], count, names.get(course.owner_id, FORMER), learners.get(course.id, 0), course.id in enrolled,
                ratings[course.id].text)
            for course, count in courses]


CATALOG = "catalog-table"


def catalog_table(rows: list[Row], empty: str) -> Table:
    """The Course Catalog: Open for everyone, Enrol while not enrolled."""
    columns = [Column("title", "Course"), Column("author", "Author"), Column("lessons", "Lessons"),
               Column("learners", "Learners"), Column("rating", "Rating"), Column("state", "State"),
               Column("actions", "")]
    return Table(CATALOG, columns, [
        {"title": Stacked(r.title, r.description), "author": r.author, "lessons": r.lessons, "learners": r.learners,
         "rating": r.rating, "state": Badge("Enrolled", "success") if r.enrolled else "",
         "actions": Actions([Action("Open", "la-book-open", href=r.view)] if r.enrolled else [
             Action("Open", "la-book-open", href=r.view),
             Action("Enrol", "la-user-plus", post=r.enrol, target=f"#{CATALOG}")])} for r in rows], empty)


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
    course: str = ""


def lessons(view: CourseView) -> list[LessonRow]:
    return [_lesson(view.course, number, item) for number, item in enumerate(view.lessons, 1)]


def _lesson(course: Course, number: int, item: LessonView) -> LessonRow:
    base, resource = f"{PATH}/{course.id}/lessons/{item.lesson.id}", item.resource
    return LessonRow(number, item.lesson.title, item.lesson.note, resource.title if resource else "",
                     resource.url if resource and resource.kind == "link" else "",
                     f"/academy/resources/{resource.id}/download" if resource and resource.kind == "file" else "",
                     item.lesson.id, base, f"{base}/delete", f"{base}/move", item.lesson.resource_id, course.id)


@dataclass(frozen=True)
class Choice:
    id: str
    title: str


def choices(resources: list[Resource]) -> list[Choice]:
    return [Choice(resource.id, resource.title) for resource in resources]


LESSONS = "lessons-table"


def lessons_table(rows: list[LessonRow]) -> Table:
    """The lessons in order, with the author's controls as icons."""
    columns = [Column("number", "#"), Column("title", "Lesson"), Column("resource", "Resource"), Column("actions", "")]
    return Table(LESSONS, columns, [
        {"number": r.number, "title": Stacked(r.title, r.note), "resource": r.resource_title,
         "actions": Actions([
             Action("Edit", "la-pen", get=f"{PATH}/{r.course}/lessons/{r.id}/edit"),
             Action("Move up", "la-arrow-up", post=r.move, target=f"#{LESSONS}", values={"direction": "up"}),
             Action("Move down", "la-arrow-down", post=r.move, target=f"#{LESSONS}", values={"direction": "down"}),
             Action("Delete", "la-trash", post=r.delete, target=f"#{LESSONS}", confirm="Delete this lesson?")])}
        for r in rows], "This course has no lessons yet.")


def lesson_fields(values: dict, resources: list["Choice"], prefix: str = "add-lesson") -> list[Field]:
    return [Field("title", "Title", "text", str(values.get("title", "")), required=True, id=f"{prefix}-title"),
            Field("note", "Note", "textarea", str(values.get("note", "")), id=f"{prefix}-note"),
            Field("resource_id", "Resource", "select", str(values.get("resource_id", "")),
                  options=[("", "No resource"), *[(c.id, c.title) for c in resources]], id=f"{prefix}-resource")]


@dataclass(frozen=True)
class HeaderButton:
    key: str
    label: str
    icon: str
    tone: str


MOVES = {"submit": ("la-paper-plane", "btn-primary"), "withdraw": ("la-undo", "btn-light")}


def header_buttons(actions: list) -> list[HeaderButton]:
    """The author's review moves as buttons for the page header."""
    return [HeaderButton(a.key, a.label, *MOVES.get(a.key, ("la-check", "btn-light"))) for a in actions]


def course_fields(values: dict, categories: list[CategoryChoice]) -> list[Field]:
    return [Field("title", "Title", "text", str(values.get("title", "")), required=True, id="details-title"),
            Field("category_id", "Category", "select", str(values.get("category_id", "")), required=True,
                  options=[(choice.id, choice.label) for choice in categories], id="details-category"),
            Field("description", "Description", "textarea", str(values.get("description", "")),
                  id="details-description")]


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
                view.status.in_catalog, when(course.created_at), view.status.author_can_edit and not frozen(course))


READER = "course-lessons-table"


def reader_table(rows: list[LessonRow], base: str, ratings: dict[str, str], done_ids: frozenset[str] | None) -> Table:
    """The lessons for a reader. A learner (done_ids is not None) also sees what is done and Mark done or Undo."""
    columns = [Column("number", "#"), Column("title", "Lesson"), Column("resource", "Resource")]
    if done_ids is not None:
        columns.append(Column("state", "Status"))
    columns.append(Column("actions", ""))
    shown = []
    for r in rows:
        items = []
        if r.open:
            items.append(Action("Open", "la-external-link-alt", href=r.open, new_tab=True))
        elif r.download:
            items.append(Action("Download", "la-download", href=r.download))
        row = {"number": r.number, "title": Stacked(r.title, r.note),
               "resource": Stacked(r.resource_title, f"Rating: {ratings[r.resource_id]}" if r.resource_id in ratings else "")}
        if done_ids is not None:
            done = r.id in done_ids
            row["state"] = Badge("Done", "success") if done else ""
            items.append(Action("Undo", "la-undo", post=f"{base}/lessons/{r.id}/undone", target=f"#{READER}") if done
                         else Action("Mark done", "la-check", post=f"{base}/lessons/{r.id}/done", target=f"#{READER}"))
        shown.append({**row, "actions": Actions(items)})
    return Table(READER, columns, shown, "This course has no lessons yet.")
