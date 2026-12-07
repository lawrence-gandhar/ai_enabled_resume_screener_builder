"""Writing and reading courses and their lessons; moving them between statuses is the reviews' job."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from ai_kit.errors import Rejected
from service_kit.audit.service import AuditService
from service_kit.columns import new_id

from app.modules.academy.authors import ADMIN
from app.modules.academy.categories.service import CategoryService
from app.modules.academy.clock import utc_today
from app.modules.academy.models import Course, CourseStatus, Lesson, Resource, Topic
from app.modules.academy.repository import Repository
from app.modules.academy.resources.service import ResourceService
from app.modules.academy.statuses.service import StatusService


@dataclass(frozen=True)
class LessonView:
    lesson: Lesson
    resource: Resource | None


@dataclass(frozen=True)
class CourseView:
    course: Course
    lessons: list[LessonView]
    status: CourseStatus
    available: bool = False  # open for enrolment today: in the catalog and inside its dates
    topics: tuple[Topic, ...] = ()


def frozen(course: Course) -> bool:
    """A published Admin course changes only through its draft."""
    return course.owner_id == ADMIN and course.version > 0


def _title(title: str) -> str:
    title = title.strip()
    if not title:
        raise Rejected("bad_course_title")
    return title


def _topic_title(title: str) -> str:
    title = title.strip()
    if not title:
        raise Rejected("bad_topic_title")
    return title


class CourseService:
    def __init__(self, repository: Repository, resources: ResourceService, statuses: StatusService,
                 categories: CategoryService, audit: AuditService, today: Callable[[], date] = utc_today) -> None:
        self._repository, self._resources, self._statuses = repository, resources, statuses
        self._categories, self._audit, self._today = categories, audit, today

    async def mine(self, owner_id: str) -> list[tuple[Course, int]]:
        courses = await self._repository.find(Course, Course.owner_id == owner_id, order=Course.created_at.desc())
        return await self._with_counts(courses)

    async def catalog(self, owner_id: str) -> list[tuple[Course, int]]:
        return await self._with_counts(await self._repository.catalog(owner_id, self._today()))

    async def view(self, owner_id: str, course_id: str) -> CourseView | None:
        course = await self._repository.get(Course, course_id)
        if course is None:
            return None
        status = await self._statuses.get(course.status_id)
        available = await self._repository.catalog_visible(course_id, self._today())
        if not (course.owner_id == owner_id or available
                or await self._repository.active_enrolment(owner_id, course_id)
                or await self._repository.is_reviewer(owner_id, course_id)):
            return None
        lessons = []
        for lesson in await self._repository.lessons_of(course_id):
            resource = await self._repository.get(Resource, lesson.resource_id) if lesson.resource_id else None
            lessons.append(LessonView(lesson, resource))
        return CourseView(course, lessons, status, available, tuple(await self._repository.topics_of(course_id)))

    async def create(self, owner_id: str, who: str, title: str, description: str,
                     category_id: str) -> Course:
        await self._categories.check(category_id)
        course = Course(id=new_id(), owner_id=owner_id, title=_title(title), description=description.strip(),
                        category_id=category_id, status_id=(await self._statuses.initial()).id)
        await self._repository.add(course)
        await self._log(who, "course.create", course)
        return await self._repository.get(Course, course.id)

    async def update(self, owner_id: str, who: str, course_id: str, title: str, description: str,
                     category_id: str) -> Course | None:
        course = await self._editable_course(owner_id, course_id)
        if course is None:
            return None
        await self._categories.check(category_id, current=course.category_id)
        await self._repository.change(Course, course_id, title=_title(title), description=description.strip(),
                                      category_id=category_id)
        await self._log(who, "course.update", course)
        return await self._repository.get(Course, course_id)

    async def delete(self, owner_id: str, who: str, course_id: str) -> bool:
        course = await self._owned_course(owner_id, course_id)
        if course is None:
            return False
        status = await self._statuses.get(course.status_id)
        if status.in_catalog or not status.author_can_edit or frozen(course) or course.draft_of:
            raise Rejected("not_editable")
        if await self._repository.has_learners(course_id):
            raise Rejected("has_learners")
        await self._repository.delete_course(course_id)
        await self._log(who, "course.delete", course)
        return True

    async def add_lesson(self, owner_id: str, who: str, course_id: str, title: str, note: str,
                         resource_id: str, topic_id: str = "") -> Lesson | None:
        course = await self._editable_course(owner_id, course_id)
        if course is None:
            return None
        values = await self._lesson_values(owner_id, title, note, resource_id)
        await self._check_topic(course_id, topic_id)
        position = await self._count_in(course_id, topic_id)
        lesson = Lesson(id=new_id(), course_id=course_id, topic_id=topic_id, position=position, **values)
        await self._repository.add(lesson)
        await self._log(who, "lesson.change", course)
        return await self._repository.get(Lesson, lesson.id)

    async def update_lesson(self, owner_id: str, who: str, course_id: str, lesson_id: str, title: str, note: str,
                            resource_id: str, topic_id: str | None = None) -> Lesson | None:
        """A topic ID of None leaves the lesson where it is."""
        course, lesson = await self._editable_lesson(owner_id, course_id, lesson_id)
        if lesson is None:
            return None
        values = await self._lesson_values(owner_id, title, note, resource_id)
        if topic_id is not None and topic_id != lesson.topic_id:
            await self._check_topic(course_id, topic_id)
            await self._repository.move_to_topic(course_id, lesson_id, topic_id)
        await self._repository.change(Lesson, lesson_id, **values)
        await self._log(who, "lesson.change", course)
        return await self._repository.get(Lesson, lesson_id)

    async def add_topic(self, owner_id: str, who: str, course_id: str, title: str) -> Topic | None:
        course = await self._editable_course(owner_id, course_id)
        if course is None:
            return None
        topic = Topic(id=new_id(), course_id=course_id, title=_topic_title(title),
                      position=len(await self._repository.topics_of(course_id)))
        await self._repository.add(topic)
        await self._log(who, "lesson.change", course)
        return await self._repository.get(Topic, topic.id)

    async def rename_topic(self, owner_id: str, who: str, course_id: str, topic_id: str, title: str) -> bool:
        course, topic = await self._editable_topic(owner_id, course_id, topic_id)
        if topic is None:
            return False
        await self._repository.change(Topic, topic_id, title=_topic_title(title))
        await self._log(who, "lesson.change", course)
        return True

    async def delete_topic(self, owner_id: str, who: str, course_id: str, topic_id: str) -> bool:
        course, topic = await self._editable_topic(owner_id, course_id, topic_id)
        if topic is None:
            return False
        if await self._count_in(course_id, topic_id):
            raise Rejected("topic_not_empty")
        await self._repository.delete_topic(course_id, topic_id)
        await self._log(who, "lesson.change", course)
        return True

    async def move_topic(self, owner_id: str, who: str, course_id: str, topic_id: str, direction: str) -> bool:
        course, topic = await self._editable_topic(owner_id, course_id, topic_id)
        if topic is None:
            return False
        await self._swap(Topic, await self._repository.topics_of(course_id), topic_id, direction, who, course)
        return True

    async def delete_lesson(self, owner_id: str, who: str, course_id: str, lesson_id: str) -> bool:
        course, lesson = await self._editable_lesson(owner_id, course_id, lesson_id)
        if lesson is None:
            return False
        if (await self._statuses.get(course.status_id)).in_catalog and (await self._repository.lesson_counts([course_id]))[course_id] == 1:
            raise Rejected("last_lesson")
        await self._repository.delete_lesson(course_id, lesson_id)
        await self._log(who, "lesson.change", course)
        return True

    async def move_lesson(self, owner_id: str, who: str, course_id: str, lesson_id: str, direction: str) -> bool:
        course, lesson = await self._editable_lesson(owner_id, course_id, lesson_id)
        if lesson is None:
            return False
        siblings = [item for item in await self._repository.lessons_of(course_id) if item.topic_id == lesson.topic_id]
        await self._swap(Lesson, siblings, lesson_id, direction, who, course)
        return True

    async def _swap(self, model, items: list, item_id: str, direction: str, who: str, course: Course) -> None:
        index = next(i for i, item in enumerate(items) if item.id == item_id)
        target = index - 1 if direction == "up" else index + 1
        if 0 <= target < len(items):
            await self._repository.swap_positions(model, items[index], items[target])
            await self._log(who, "lesson.change", course)

    async def _count_in(self, course_id: str, topic_id: str) -> int:
        return sum(item.topic_id == topic_id for item in await self._repository.lessons_of(course_id))

    async def _check_topic(self, course_id: str, topic_id: str) -> None:
        if topic_id and topic_id not in {topic.id for topic in await self._repository.topics_of(course_id)}:
            raise Rejected("bad_topic")

    async def _editable_topic(self, owner_id: str, course_id: str, topic_id: str) -> tuple[Course | None, Topic | None]:
        course = await self._editable_course(owner_id, course_id)
        topic = await self._repository.get(Topic, topic_id) if course is not None else None
        return course, topic if topic is not None and topic.course_id == course_id else None

    async def _with_counts(self, courses: list[Course]) -> list[tuple[Course, int]]:
        counts = await self._repository.lesson_counts([c.id for c in courses])
        return [(course, counts.get(course.id, 0)) for course in courses]

    async def _lesson_values(self, owner_id: str, title: str, note: str, resource_id: str) -> dict:
        title, note, resource_id = title.strip(), note.strip(), resource_id.strip()
        if not title or not (note or resource_id):
            raise Rejected("bad_lesson")
        if resource_id:
            resource = await self._repository.get(Resource, resource_id)
            if resource is None or resource.owner_id != owner_id:
                raise Rejected("bad_resource")
        return {"title": title, "note": note, "resource_id": resource_id}

    async def _owned_course(self, owner_id: str, course_id: str) -> Course | None:
        course = await self._repository.get(Course, course_id)
        return course if course is not None and course.owner_id == owner_id else None

    async def _editable_course(self, owner_id: str, course_id: str) -> Course | None:
        """The author's course, if its status lets the author edit; otherwise Rejected("not_editable")."""
        course = await self._owned_course(owner_id, course_id)
        if course is not None and (frozen(course) or not (await self._statuses.get(course.status_id)).author_can_edit):
            raise Rejected("not_editable")
        return course

    async def _editable_lesson(self, owner_id: str, course_id: str, lesson_id: str) -> tuple[Course | None, Lesson | None]:
        course = await self._editable_course(owner_id, course_id)
        lesson = await self._repository.get(Lesson, lesson_id) if course is not None else None
        return course, lesson if lesson is not None and lesson.course_id == course_id else None

    async def _log(self, who: str, action: str, course: Course) -> None:
        await self._audit.record(who, action, course.title, "success", {"course_id": course.id})
