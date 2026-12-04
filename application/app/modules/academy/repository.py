"""The module's data access: the shared repository plus the Academy's own queries."""

from service_kit.repository import Repository as SharedRepository
from sqlalchemy import delete, func, select, update

from app.modules.academy.models import Course, Lesson, Resource


class Repository(SharedRepository):
    async def shared_by_others(self, owner_id: str) -> list[Resource]:
        """Resources somebody else marked Shared, newest first."""
        return await self.find(Resource, Resource.shared.is_(True), Resource.owner_id != owner_id,
                               order=Resource.created_at.desc())

    async def lesson_counts(self, course_ids: list[str]) -> dict[str, int]:
        """How many lessons each course has; a course with none is absent."""
        if not course_ids:
            return {}
        query = select(Lesson.course_id, func.count()).where(Lesson.course_id.in_(course_ids)).group_by(Lesson.course_id)
        async with self._sessions() as session:
            return {course_id: count for course_id, count in await session.execute(query)}

    async def lessons_of(self, course_id: str) -> list[Lesson]:
        return await self.find(Lesson, Lesson.course_id == course_id, order=Lesson.position)

    async def resource_in_use(self, resource_id: str) -> bool:
        return bool(await self.find(Lesson, Lesson.resource_id == resource_id))

    async def resource_in_published_course(self, resource_id: str) -> bool:
        query = (select(Lesson.id).join(Course, Course.id == Lesson.course_id)
                 .where(Lesson.resource_id == resource_id, Course.status == "published").limit(1))
        async with self._sessions() as session:
            return await session.scalar(query) is not None

    async def catalog(self, owner_id: str) -> list[Course]:
        """Published courses of other people, newest first."""
        return await self.find(Course, Course.status == "published", Course.owner_id != owner_id,
                               order=Course.created_at.desc())

    async def delete_course(self, course_id: str) -> None:
        """The lessons and the course go together or not at all."""
        async with self._sessions.begin() as session:
            await session.execute(delete(Lesson).where(Lesson.course_id == course_id))
            await session.execute(delete(Course).where(Course.id == course_id))

    async def delete_lesson(self, course_id: str, lesson_id: str) -> None:
        """Remove a lesson and renumber the rest from 0 in one transaction."""
        async with self._sessions.begin() as session:
            await session.execute(delete(Lesson).where(Lesson.id == lesson_id))
            rest = await session.scalars(select(Lesson).where(Lesson.course_id == course_id).order_by(Lesson.position))
            for position, lesson in enumerate(rest):
                lesson.position = position

    async def swap_lessons(self, first: Lesson, second: Lesson) -> None:
        """Exchange the places of two lessons in one transaction."""
        async with self._sessions.begin() as session:
            await session.execute(update(Lesson).where(Lesson.id == first.id).values(position=second.position))
            await session.execute(update(Lesson).where(Lesson.id == second.id).values(position=first.position))
