"""The course pages as plain rows for their templates."""

from dataclasses import dataclass

from service_kit.web import when
from ui_kit import Action, Actions, Badge, Column, Field, Stacked, Table

from app.modules.academy.categories.service import CategoryChoice
from app.modules.academy.courses.content import embed
from app.modules.academy.courses.service import CourseView, LessonView, frozen
from app.modules.academy.errors import message
from app.modules.academy.models import Course, CourseStatus, ImportJob, Resource

PATH = "/academy/courses"
CREATED = "/academy/created"
CREATED_NOTICES = {"created": "Course created.", "deleted": "Course deleted."}
EDIT_NOTICES = {"saved": "Saved.", "import_started": "The PDF is being imported. The lessons appear here as they are made."}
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
    # the author's controls
    id: str
    action: str
    delete: str
    move: str
    topic_id: str = ""


def lessons(view: CourseView) -> list[LessonRow]:
    return [_lesson(view.course, number, item) for number, item in enumerate(view.lessons, 1)]


def _lesson(course: Course, number: int, item: LessonView) -> LessonRow:
    base = f"{PATH}/{course.id}/lessons/{item.lesson.id}"
    return LessonRow(number, item.lesson.title, item.lesson.id, base, f"{base}/delete", f"{base}/move",
                     item.lesson.topic_id)


def page_blocks(item: LessonView) -> list[dict]:
    """A lesson's blocks for reading: a resource block carries what to show and where it opens."""
    shown = []
    for block in item.blocks:
        if block["type"] == "video":
            shown.append({"type": "video", "data": {**block["data"], "embed": embed(block["data"]["url"])}})
            continue
        if block["type"] != "resource":
            shown.append(block)
            continue
        resource = item.resources.get(block["data"]["resource_id"])
        if resource is not None:
            shown.append({"type": "resource", "data": {
                "id": resource.id, "title": resource.title,
                "open": resource.url if resource.kind == "link" else "",
                "download": f"/academy/resources/{resource.id}/download" if resource.kind == "file" else ""}})
    return shown


@dataclass(frozen=True)
class Choice:
    id: str
    title: str


def choices(resources: list[Resource]) -> list[Choice]:
    return [Choice(resource.id, resource.title) for resource in resources]


def lesson_fields(values: dict, prefix: str = "add-lesson", topics: tuple = ()) -> list[Field]:
    return [Field("title", "Title", "text", str(values.get("title", "")), required=True, id=f"{prefix}-title"),
            Field("topic_id", "Topic", "select", str(values.get("topic_id") or ""),
                  options=[("", "No topic"), *[(t.id, t.title) for t in topics]], id=f"{prefix}-topic")]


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


def topic_fields(title: str = "", prefix: str = "add-topic") -> list[Field]:
    return [Field("title", "Title", "text", title, required=True, id=f"{prefix}-title")]


OUTLINE = "course-outline"


@dataclass(frozen=True)
class Node:
    title: str
    href: str
    current: bool = False
    done: bool = False


@dataclass(frozen=True)
class Folder:
    title: str
    nodes: list[Node]
    tools: Actions | None = None


@dataclass(frozen=True)
class Outline:
    id: str
    overview: Node
    nodes: list[Node]  # lessons without a topic
    folders: list[Folder]


def outline(view: CourseView, base: str, selected: str = "", done_ids: frozenset[str] = frozenset(),
            editable: bool = False) -> Outline:
    """The course as a tree. `base` is the page address; an editable tree also has the topic controls."""
    def nodes(topic_id: str) -> list[Node]:
        return [Node(item.lesson.title, f"{base}?lesson={item.lesson.id}", item.lesson.id == selected,
                     item.lesson.id in done_ids) for item in view.lessons if item.lesson.topic_id == topic_id]

    def tools(topic_id: str) -> Actions:
        root = f"{PATH}/{view.course.id}"
        topic, target = f"{root}/topics/{topic_id}", f"#{OUTLINE}"
        return Actions([
            Action("Add lesson", "la-plus", get=f"{root}/lessons/new?topic={topic_id}"),
            Action("Rename topic", "la-pen", get=f"{topic}/edit"),
            Action("Move up", "la-arrow-up", post=f"{topic}/move", target=target, values={"direction": "up"}),
            Action("Move down", "la-arrow-down", post=f"{topic}/move", target=target, values={"direction": "down"}),
            Action("Delete topic", "la-trash", post=f"{topic}/delete", target=target, confirm="Delete this topic?")])

    return Outline(OUTLINE, Node("Course overview", base, not selected), nodes(""),
                   [Folder(topic.title, nodes(topic.id), tools(topic.id) if editable else None) for topic in view.topics])


def lesson_tools(row: LessonRow) -> Actions:
    target = f"#{OUTLINE}"
    return Actions([
        Action("Edit", "la-pen", get=f"{row.action}/edit"),
        Action("Move up", "la-arrow-up", post=row.move, target=target, values={"direction": "up"}),
        Action("Move down", "la-arrow-down", post=row.move, target=target, values={"direction": "down"}),
        Action("Delete", "la-trash", post=row.delete, target=target, confirm="Delete this lesson?")])


@dataclass(frozen=True)
class Selected:
    """The lesson on show, with its neighbours in outline order."""

    row: LessonRow
    previous: str
    next: str
    blocks: list[dict]  # for reading
    source: list[dict]  # as stored, for the editor


def selected(view: CourseView, base: str, lesson_id: str) -> Selected | None:
    rows = lessons(view)
    for index, row in enumerate(rows):
        if row.id == lesson_id:
            return Selected(row, f"{base}?lesson={rows[index - 1].id}" if index else "",
                            f"{base}?lesson={rows[index + 1].id}" if index + 1 < len(rows) else "",
                            page_blocks(view.lessons[index]), view.lessons[index].blocks)
    return None


def _count(number: int, word: str) -> str:
    return f"{number} {word}" + ("" if number == 1 else "s")


def import_view(row: ImportJob | None, base: str) -> dict | None:
    """What the import card says about the course's newest import; None before the first."""
    if row is None:
        return None
    view = {"refresh": f"{base}/import/status", "polling": False, "detail": ""}
    if row.status in ("queued", "processing"):
        view |= {"polling": True, "tone": "busy", "text": "Importing the PDF. This can take several minutes."}
    elif row.status == "failed":
        view |= {"tone": "danger", "text": message(row.error_code or "internal_error")}
    else:
        made = _count(row.lessons, "lesson")
        view |= {"tone": "success", "text": f"Created {_count(row.topics, 'topic') + ' and ' if row.topics else ''}{made}."}
    if row.status != "queued" and row.lessons and row.plain:
        view["detail"] = (f"{_count(row.plain, 'section')} kept {'its' if row.plain == 1 else 'their'} original text "
                          "because the PDF could not be tidied. Check them in the editor.")
    return view
