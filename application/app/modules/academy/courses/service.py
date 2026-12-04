"""Writing, publishing and reading courses and their lessons."""

from dataclasses import dataclass

from ai_kit.errors import Rejected
from service_kit.audit.service import AuditService
from service_kit.columns import new_id

from app.modules.academy.categories.service import CategoryService
from app.modules.academy.models import Course, CourseStatus, Lesson, Resource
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


def _title(title: str) -> str:
    title = title.strip()
    if not title:
        raise Rejected("bad_course_title")
    return title


class CourseService:
    def __init__(self, repository: Repository, resources: ResourceService, statuses: StatusService,
                 categories: CategoryService, audit: AuditService) -> None:
        self._repository, self._resources, self._statuses = repository, resources, statuses
        self._categories, self._audit = categories, audit

    async def mine(self, owner_id: str) -> list[tuple[Course, int]]:
        courses = await self._repository.find(Course, Course.owner_id == owner_id, order=Course.created_at.desc())
        return await self._with_counts(courses)

    async def catalog(self, owner_id: str) -> list[tuple[Course, int]]:
        return await self._with_counts(await self._repository.catalog(owner_id))

    async def view(self, owner_id: str, course_id: str) -> CourseView | None:
        course = await self._repository.get(Course, course_id)
        if course is None:
            return None
        status = await self._statuses.get(course.status_id)
        if not (course.owner_id == owner_id or status.in_catalog
                or await self._repository.active_enrolment(owner_id, course_id)):
            return None
        lessons = []
        for lesson in await self._repository.lessons_of(course_id):
            resource = await self._repository.get(Resource, lesson.resource_id) if lesson.resource_id else None
            lessons.append(LessonView(lesson, resource))
        return CourseView(course, lessons, status)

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
        course = await self._owned_course(owner_id, course_id)
        if course is None:
            return None
        await self._categories.check(category_id, current=course.category_id)
        await self._repository.change(Course, course_id, title=_title(title), description=description.strip(),
                                      category_id=category_id)
        await self._log(who, "course.update", course)
        return await self._repository.get(Course, course_id)

    async def publish(self, owner_id: str, who: str, course_id: str) -> Course | None:
        course = await self._owned_course(owner_id, course_id)
        if course is None:
            return None
        if course.locked:
            raise Rejected("locked")
        if not await self._repository.lesson_counts([course_id]):
            raise Rejected("no_lessons")
        return await self._set_status(who, course, "approved", "course.publish")

    async def unpublish(self, owner_id: str, who: str, course_id: str) -> Course | None:
        course = await self._owned_course(owner_id, course_id)
        if course is None:
            return None
        return await self._set_status(who, course, "draft", "course.unpublish")

    async def delete(self, owner_id: str, who: str, course_id: str) -> bool:
        course = await self._owned_course(owner_id, course_id)
        if course is None:
            return False
        if await self._repository.has_learners(course_id):
            raise Rejected("has_learners")
        await self._repository.delete_course(course_id)
        await self._log(who, "course.delete", course)
        return True

    async def add_lesson(self, owner_id: str, who: str, course_id: str, title: str, note: str,
                         resource_id: str) -> Lesson | None:
        course = await self._owned_course(owner_id, course_id)
        if course is None:
            return None
        values = await self._lesson_values(owner_id, title, note, resource_id)
        position = len(await self._repository.lessons_of(course_id))
        lesson = Lesson(id=new_id(), course_id=course_id, position=position, **values)
        await self._repository.add(lesson)
        await self._log(who, "lesson.change", course)
        return await self._repository.get(Lesson, lesson.id)

    async def update_lesson(self, owner_id: str, who: str, course_id: str, lesson_id: str, title: str, note: str,
                            resource_id: str) -> Lesson | None:
        course, lesson = await self._owned_lesson(owner_id, course_id, lesson_id)
        if lesson is None:
            return None
        await self._repository.change(Lesson, lesson_id, **await self._lesson_values(owner_id, title, note, resource_id))
        await self._log(who, "lesson.change", course)
        return await self._repository.get(Lesson, lesson_id)

    async def delete_lesson(self, owner_id: str, who: str, course_id: str, lesson_id: str) -> bool:
        course, lesson = await self._owned_lesson(owner_id, course_id, lesson_id)
        if lesson is None:
            return False
        if (await self._statuses.get(course.status_id)).in_catalog and (await self._repository.lesson_counts([course_id]))[course_id] == 1:
            raise Rejected("last_lesson")
        await self._repository.delete_lesson(course_id, lesson_id)
        await self._log(who, "lesson.change", course)
        return True

    async def move_lesson(self, owner_id: str, who: str, course_id: str, lesson_id: str, direction: str) -> bool:
        course, lesson = await self._owned_lesson(owner_id, course_id, lesson_id)
        if lesson is None:
            return False
        lessons = await self._repository.lessons_of(course_id)
        index = next(i for i, item in enumerate(lessons) if item.id == lesson_id)
        target = index - 1 if direction == "up" else index + 1
        if 0 <= target < len(lessons):
            await self._repository.swap_lessons(lesson, lessons[target])
            await self._log(who, "lesson.change", course)
        return True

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

    async def _set_status(self, who: str, course: Course, key: str, action: str) -> Course:
        """INTERIM: the author's moves go to a seeded key until phase 8 adds transitions."""
        await self._repository.change(Course, course.id, status_id=(await self._statuses.by_key(key)).id)
        await self._log(who, action, course)
        return await self._repository.get(Course, course.id)

    async def _owned_course(self, owner_id: str, course_id: str) -> Course | None:
        course = await self._repository.get(Course, course_id)
        return course if course is not None and course.owner_id == owner_id else None

    async def _owned_lesson(self, owner_id: str, course_id: str, lesson_id: str) -> tuple[Course | None, Lesson | None]:
        course = await self._owned_course(owner_id, course_id)
        lesson = await self._repository.get(Lesson, lesson_id) if course is not None else None
        return course, lesson if lesson is not None and lesson.course_id == course_id else None

    async def _log(self, who: str, action: str, course: Course) -> None:
        await self._audit.record(who, action, course.title, "success", {"course_id": course.id})
