"""The Admin's own courses: published without review, and changed through a draft that waits for Publish."""

from ai_kit.errors import Rejected
from service_kit.audit.service import AuditService
from service_kit.columns import new_id

from app.modules.academy.authors import ADMIN
from app.modules.academy.models import Course, Lesson, LessonResource, ReviewEvent, Topic
from app.modules.academy.repository import Repository
from app.modules.academy.statuses.service import StatusService

DETAILS = ("title", "description", "category_id")


class VersionService:
    """Every method takes the live course's ID and answers None for anything but an Admin course."""

    def __init__(self, repository: Repository, statuses: StatusService, audit: AuditService) -> None:
        self._repository, self._statuses, self._audit = repository, statuses, audit

    async def draft(self, course_id: str) -> Course | None:
        """The unpublished changes of a course, if there are any."""
        return await self._repository.draft_of(course_id)

    async def edit(self, who: str, course_id: str) -> Course | None:
        """The course to edit: itself until its first publish, afterwards its draft, made on first use."""
        course = await self._course(course_id)
        if course is None or not course.version:
            return course
        found = await self._repository.draft_of(course_id)
        if found is not None:
            return found
        draft = Course(id=new_id(), owner_id=ADMIN, draft_of=course_id, status_id=(await self._statuses.initial()).id,
                       **{name: getattr(course, name) for name in DETAILS})
        copies = {topic.id: Topic(id=new_id(), course_id=draft.id, position=topic.position, title=topic.title)
                  for topic in await self._repository.topics_of(course_id)}
        lessons = [Lesson(id=new_id(), course_id=draft.id, origin_id=lesson.id, position=lesson.position,
                          topic_id=copies[lesson.topic_id].id if lesson.topic_id else "",
                          title=lesson.title, content=lesson.content)
                   for lesson in await self._repository.lessons_of(course_id)]
        used = await self._repository.resource_links(course_id)
        links = [LessonResource(lesson_id=copy.id, resource_id=rid)
                 for copy in lessons for rid in used.get(copy.origin_id, [])]
        await self._repository.add_draft(draft, list(copies.values()), lessons, links)
        await self._log(who, "course.update", course)
        return await self._repository.get(Course, draft.id)

    async def publish(self, who: str, course_id: str) -> Course | None:
        """Put the course in the catalog, first applying its draft as the next version."""
        course = await self._course(course_id)
        if course is None:
            return None
        draft = await self._repository.draft_of(course_id)
        source = draft or course
        if not await self._repository.lesson_counts([source.id]):
            raise Rejected("no_lessons")
        live = next(status for status in await self._statuses.all() if status.in_catalog)
        if draft is None and course.status_id == live.id:
            raise Rejected("bad_action")
        version = course.version + 1 if draft is not None or not course.version else course.version
        await self._repository.publish(course_id, draft.id if draft else "", version,
                                       self._event(course, live.id, "publish", f"Version {version}"))
        await self._log(who, "course.publish", course)
        return await self._repository.get(Course, course_id)

    async def unpublish(self, who: str, course_id: str) -> Course | None:
        course = await self._course(course_id)
        if course is None:
            return None
        if not (await self._statuses.get(course.status_id)).in_catalog:
            raise Rejected("bad_action")
        hidden = next(status for status in await self._statuses.all() if status.key == "unpublished")
        if not await self._repository.apply_move(course_id, course.status_id,
                                                 self._event(course, hidden.id, "unpublish")):
            raise Rejected("bad_action")
        await self._log(who, "course.unpublish", course)
        return await self._repository.get(Course, course_id)

    async def discard(self, who: str, course_id: str) -> Course | None:
        course = await self._course(course_id)
        if course is None:
            return None
        draft = await self._repository.draft_of(course_id)
        if draft is None:
            raise Rejected("bad_action")
        await self._repository.delete_course(draft.id)
        await self._log(who, "course.discard", course)
        return course

    async def _course(self, course_id: str) -> Course | None:
        course = await self._repository.get(Course, course_id)
        return course if course is not None and course.owner_id == ADMIN and not course.draft_of else None

    @staticmethod
    def _event(course: Course, to_status_id: str, action: str, note: str = "") -> ReviewEvent:
        return ReviewEvent(course_id=course.id, actor_id=ADMIN, action=action, from_status_id=course.status_id,
                           to_status_id=to_status_id, feedback=note)

    async def _log(self, who: str, action: str, course: Course) -> None:
        await self._audit.record(who, action, course.title, "success", {"course_id": course.id})
