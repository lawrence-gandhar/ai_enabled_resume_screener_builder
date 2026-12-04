"""The module's data access: the shared repository plus the Academy's own queries."""

from service_kit.repository import Repository as SharedRepository
from sqlalchemy import delete, func, select, update

from app.modules.academy.models import Category, Course, CourseStatus, Enrolment, Lesson, LessonProgress, Rating, Resource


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

    async def categories(self) -> list[Category]:
        """Every category, parents first by their sort and name, each followed by its children."""
        everything = await self.find(Category)
        key = lambda c: (c.sort, c.name)
        tops = sorted((c for c in everything if not c.parent_id), key=key)
        known = {c.id for c in tops}
        ordered = []
        for top in tops:
            ordered.append(top)
            ordered += sorted((c for c in everything if c.parent_id == top.id), key=key)
        ordered += sorted((c for c in everything if c.parent_id and c.parent_id not in known), key=key)
        return ordered

    async def status_map(self) -> dict[str, CourseStatus]:
        """Every course status by ID, active or not."""
        return {status.id: status for status in await self.find(CourseStatus)}

    async def resource_in_catalog_course(self, resource_id: str) -> bool:
        query = (select(Lesson.id).join(Course, Course.id == Lesson.course_id)
                 .join(CourseStatus, CourseStatus.id == Course.status_id)
                 .where(Lesson.resource_id == resource_id, CourseStatus.in_catalog.is_(True)).limit(1))
        async with self._sessions() as session:
            return await session.scalar(query) is not None

    async def catalog(self, owner_id: str) -> list[Course]:
        """Courses of other people whose status is in the catalog, newest first."""
        query = (select(Course).join(CourseStatus, CourseStatus.id == Course.status_id)
                 .where(CourseStatus.in_catalog.is_(True), Course.owner_id != owner_id)
                 .order_by(Course.created_at.desc()))
        async with self._sessions() as session:
            return list(await session.scalars(query))

    async def catalog_visible(self, course_id: str) -> bool:
        """Whether the course's status is in the catalog."""
        query = (select(Course.id).join(CourseStatus, CourseStatus.id == Course.status_id)
                 .where(Course.id == course_id, CourseStatus.in_catalog.is_(True)))
        async with self._sessions() as session:
            return await session.scalar(query) is not None

    async def active_enrolment(self, learner_id: str, course_id: str) -> Enrolment | None:
        """The learner's enrolment in the course unless they left it."""
        found = await self.find(Enrolment, Enrolment.learner_id == learner_id, Enrolment.course_id == course_id,
                                Enrolment.state != "unenrolled")
        return found[0] if found else None

    async def enrolment(self, learner_id: str, course_id: str) -> Enrolment | None:
        """The learner's enrolment in the course in any state."""
        found = await self.find(Enrolment, Enrolment.learner_id == learner_id, Enrolment.course_id == course_id)
        return found[0] if found else None

    async def enrolments_of(self, learner_id: str) -> list[Enrolment]:
        """The learner's active enrolments, newest first."""
        return await self.find(Enrolment, Enrolment.learner_id == learner_id, Enrolment.state != "unenrolled",
                               order=Enrolment.created_at.desc())

    async def all_courses(self) -> list[Course]:
        """Every course, newest first."""
        return await self.find(Course, order=Course.created_at.desc())

    async def enrolments_for_course(self, course_id: str) -> list[Enrolment]:
        """Every enrolment in the course in any state, oldest first."""
        return await self.find(Enrolment, Enrolment.course_id == course_id, order=Enrolment.created_at)

    async def enrolments_all(self, learner_id: str) -> list[Enrolment]:
        """The learner's enrolments in any state, newest first."""
        return await self.find(Enrolment, Enrolment.learner_id == learner_id, order=Enrolment.created_at.desc())

    async def done_lesson_ids(self, enrolment_id: str) -> set[str]:
        rows = await self.find(LessonProgress, LessonProgress.enrolment_id == enrolment_id)
        return {row.lesson_id for row in rows}

    async def done_counts(self, enrolment_ids: list[str]) -> dict[str, int]:
        """How many lessons each enrolment has done; one with none is absent."""
        if not enrolment_ids:
            return {}
        query = (select(LessonProgress.enrolment_id, func.count()).where(LessonProgress.enrolment_id.in_(enrolment_ids))
                 .group_by(LessonProgress.enrolment_id))
        async with self._sessions() as session:
            return {enrolment_id: count for enrolment_id, count in await session.execute(query)}

    async def learner_counts(self, course_ids: list[str]) -> dict[str, int]:
        """Active enrolments per course; a course with none is absent."""
        if not course_ids:
            return {}
        query = (select(Enrolment.course_id, func.count())
                 .where(Enrolment.course_id.in_(course_ids), Enrolment.state != "unenrolled")
                 .group_by(Enrolment.course_id))
        async with self._sessions() as session:
            return {course_id: count for course_id, count in await session.execute(query)}

    async def has_learners(self, course_id: str) -> bool:
        return bool(await self.learner_counts([course_id]))

    async def resource_in_enrolled_course(self, learner_id: str, resource_id: str) -> bool:
        query = (select(Lesson.id).join(Enrolment, Enrolment.course_id == Lesson.course_id)
                 .where(Lesson.resource_id == resource_id, Enrolment.learner_id == learner_id,
                        Enrolment.state != "unenrolled").limit(1))
        async with self._sessions() as session:
            return await session.scalar(query) is not None

    async def mark_done(self, enrolment_id: str, lesson_id: str, done: bool) -> None:
        """Record or clear one lesson as done; doing either twice changes nothing."""
        async with self._sessions.begin() as session:
            same = (LessonProgress.enrolment_id == enrolment_id, LessonProgress.lesson_id == lesson_id)
            if not done:
                await session.execute(delete(LessonProgress).where(*same))
            elif await session.scalar(select(LessonProgress.id).where(*same)) is None:
                session.add(LessonProgress(enrolment_id=enrolment_id, lesson_id=lesson_id))

    async def rating(self, rater_id: str, kind: str, target_id: str) -> Rating | None:
        found = await self.find(Rating, Rating.rater_id == rater_id, Rating.target_kind == kind,
                                Rating.target_id == target_id)
        return found[0] if found else None

    async def ratings_for(self, kind: str, target_id: str) -> list[Rating]:
        """Every rating of one course or resource, newest first."""
        return await self.find(Rating, Rating.target_kind == kind, Rating.target_id == target_id,
                               order=Rating.updated_at.desc())

    async def rating_totals(self, kind: str, target_ids: list[str]) -> dict[str, tuple[int, int]]:
        """Sum of stars and number of ratings per target; an unrated target is absent."""
        if not target_ids:
            return {}
        query = (select(Rating.target_id, func.sum(Rating.stars), func.count())
                 .where(Rating.target_kind == kind, Rating.target_id.in_(target_ids)).group_by(Rating.target_id))
        async with self._sessions() as session:
            return {target: (int(total), count) for target, total, count in await session.execute(query)}

    async def lesson_uses(self, course_id: str, resource_id: str) -> bool:
        return bool(await self.find(Lesson, Lesson.course_id == course_id, Lesson.resource_id == resource_id))

    async def delete_ratings(self, kind: str, target_id: str) -> None:
        await self.remove(Rating, Rating.target_kind == kind, Rating.target_id == target_id)

    async def delete_course(self, course_id: str) -> None:
        """The progress, enrolments, lessons and the course go together or not at all."""
        async with self._sessions.begin() as session:
            enrolments = select(Enrolment.id).where(Enrolment.course_id == course_id)
            await session.execute(delete(LessonProgress).where(LessonProgress.enrolment_id.in_(enrolments)))
            await session.execute(delete(Enrolment).where(Enrolment.course_id == course_id))
            await session.execute(delete(Lesson).where(Lesson.course_id == course_id))
            await session.execute(delete(Rating).where(Rating.target_kind == "course", Rating.target_id == course_id))
            await session.execute(delete(Course).where(Course.id == course_id))

    async def delete_lesson(self, course_id: str, lesson_id: str) -> None:
        """Remove a lesson and renumber the rest from 0 in one transaction."""
        async with self._sessions.begin() as session:
            await session.execute(delete(LessonProgress).where(LessonProgress.lesson_id == lesson_id))
            await session.execute(delete(Lesson).where(Lesson.id == lesson_id))
            rest = await session.scalars(select(Lesson).where(Lesson.course_id == course_id).order_by(Lesson.position))
            for position, lesson in enumerate(rest):
                lesson.position = position

    async def swap_lessons(self, first: Lesson, second: Lesson) -> None:
        """Exchange the places of two lessons in one transaction."""
        async with self._sessions.begin() as session:
            await session.execute(update(Lesson).where(Lesson.id == first.id).values(position=second.position))
            await session.execute(update(Lesson).where(Lesson.id == second.id).values(position=first.position))
