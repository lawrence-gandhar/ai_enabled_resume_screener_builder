"""The module's data access: the shared repository plus the Academy's own queries."""

from datetime import date, datetime

from service_kit.repository import Repository as SharedRepository
from ai_kit.jobs import is_busy
from sqlalchemy import and_, case, delete, func, not_, or_, select, update

from app.modules.academy.models import (
    Category, Course, CourseReviewer, CourseStatus, Enrolment, Lesson, LessonProgress, Rating, Resource, ReviewEvent,
    StatusTransition,
    Topic, Image, LessonResource, ImportJob)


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

    async def category_course_counts(self) -> dict[str, int]:
        """How many courses each category has, in one query; a category with none is absent."""
        query = select(Course.category_id, func.count()).where(Course.draft_of == "").group_by(Course.category_id)
        async with self._sessions() as session:
            return {category_id: count for category_id, count in await session.execute(query)}

    async def lessons_of(self, course_id: str) -> list[Lesson]:
        """The lessons in outline order: those without a topic first, then topic by topic."""
        query = (select(Lesson).outerjoin(Topic, Topic.id == Lesson.topic_id).where(Lesson.course_id == course_id)
                 .order_by(func.coalesce(Topic.position, -1), Lesson.position))
        async with self._sessions() as session:
            return list(await session.scalars(query))

    async def topics_of(self, course_id: str) -> list[Topic]:
        return await self.find(Topic, Topic.course_id == course_id, order=Topic.position)

    async def latest_import(self, course_id: str) -> ImportJob | None:
        found = await self.find(ImportJob, ImportJob.course_id == course_id, order=ImportJob.created_at.desc())
        return found[0] if found else None

    async def running_import(self, course_id: str) -> ImportJob | None:
        """The course's import that is still going; one untouched for an hour is presumed lost."""
        found = await self.latest_import(course_id)
        return found if found is not None and is_busy(found) else None

    async def resource_in_use(self, resource_id: str) -> bool:
        return bool(await self.find(LessonResource, LessonResource.resource_id == resource_id))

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

    @staticmethod
    def _started(today: date):
        return or_(Course.starts_on.is_(None), Course.starts_on <= today)

    @staticmethod
    def _not_ended(today: date):
        return or_(Course.ends_on.is_(None), Course.ends_on >= today)

    @classmethod
    def _available(cls, today: date):
        """The status is in the catalog and today is inside the course's dates; an empty date is open."""
        return and_(CourseStatus.in_catalog.is_(True), cls._started(today), cls._not_ended(today))

    async def windows(self, today: date) -> dict[str, str]:
        """Every course's availability today, from the same rule the catalog uses."""
        window = case((CourseStatus.in_catalog.is_(False), "Not in catalog"),
                      (not_(self._started(today)), "Not started"),
                      (not_(self._not_ended(today)), "Ended"), else_="Open")
        query = select(Course.id, window).join(CourseStatus, CourseStatus.id == Course.status_id)
        async with self._sessions() as session:
            return {course_id: label for course_id, label in await session.execute(query)}

    async def resource_in_catalog_course(self, resource_id: str, today: date) -> bool:
        query = (select(Lesson.id).join(LessonResource, LessonResource.lesson_id == Lesson.id).join(Course, Course.id == Lesson.course_id)
                 .join(CourseStatus, CourseStatus.id == Course.status_id)
                 .where(LessonResource.resource_id == resource_id, self._available(today)).limit(1))
        async with self._sessions() as session:
            return await session.scalar(query) is not None

    async def resource_in_reviewed_course(self, reviewer_id: str, resource_id: str) -> bool:
        query = (select(Lesson.id).join(LessonResource, LessonResource.lesson_id == Lesson.id).join(CourseReviewer, CourseReviewer.course_id == Lesson.course_id)
                 .where(LessonResource.resource_id == resource_id, CourseReviewer.reviewer_id == reviewer_id).limit(1))
        async with self._sessions() as session:
            return await session.scalar(query) is not None

    async def catalog(self, owner_id: str, today: date) -> list[Course]:
        """Courses of other people that are available today, newest first."""
        query = (select(Course).join(CourseStatus, CourseStatus.id == Course.status_id)
                 .where(self._available(today), Course.owner_id != owner_id)
                 .order_by(Course.created_at.desc()))
        async with self._sessions() as session:
            return list(await session.scalars(query))

    async def catalog_visible(self, course_id: str, today: date) -> bool:
        """Whether the course is available today."""
        query = (select(Course.id).join(CourseStatus, CourseStatus.id == Course.status_id)
                 .where(Course.id == course_id, self._available(today)))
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
        return await self.find(Course, Course.draft_of == "", order=Course.created_at.desc())

    async def courses_matching(self, text: str = "", status_ids: set[str] | None = None, category_id: str = "",
                               author_id: str = "") -> list[Course]:
        """Courses whose title contains the text and that match each given field; newest first."""
        where = [Course.draft_of == ""]
        if text:
            where.append(Course.title.icontains(text, autoescape=True))
        if status_ids is not None:
            where.append(Course.status_id.in_(status_ids))
        if category_id:
            where.append(Course.category_id == category_id)
        if author_id:
            where.append(Course.owner_id == author_id)
        return await self.find(Course, *where, order=Course.created_at.desc())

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
        query = (select(Lesson.id).join(LessonResource, LessonResource.lesson_id == Lesson.id).join(Enrolment, Enrolment.course_id == Lesson.course_id)
                 .where(LessonResource.resource_id == resource_id, Enrolment.learner_id == learner_id,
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
        query = (select(Lesson.id).join(LessonResource, LessonResource.lesson_id == Lesson.id)
                 .where(Lesson.course_id == course_id, LessonResource.resource_id == resource_id).limit(1))
        async with self._sessions() as session:
            return await session.scalar(query) is not None

    async def add_lesson(self, lesson: Lesson, resource_ids: list[str]) -> None:
        async with self._sessions.begin() as session:
            session.add(lesson)
            await session.flush()
            session.add_all([LessonResource(lesson_id=lesson.id, resource_id=rid) for rid in resource_ids])

    async def set_content(self, lesson_id: str, content: str, resource_ids: list[str]) -> None:
        async with self._sessions.begin() as session:
            await session.execute(update(Lesson).where(Lesson.id == lesson_id).values(content=content))
            await self._link(session, lesson_id, resource_ids)

    @staticmethod
    async def _link(session, lesson_id: str, resource_ids: list[str]) -> None:
        """Replace a lesson's resource links."""
        await session.execute(delete(LessonResource).where(LessonResource.lesson_id == lesson_id))
        session.add_all([LessonResource(lesson_id=lesson_id, resource_id=rid) for rid in resource_ids])

    async def resource_links(self, course_id: str) -> dict[str, list[str]]:
        """The resource IDs of each lesson of a course; a lesson with none is absent."""
        query = (select(LessonResource.lesson_id, LessonResource.resource_id)
                 .join(Lesson, Lesson.id == LessonResource.lesson_id).where(Lesson.course_id == course_id))
        found: dict[str, list[str]] = {}
        async with self._sessions() as session:
            for lesson_id, resource_id in await session.execute(query):
                found.setdefault(lesson_id, []).append(resource_id)
        return found

    async def delete_ratings(self, kind: str, target_id: str) -> None:
        await self.remove(Rating, Rating.target_kind == kind, Rating.target_id == target_id)

    async def delete_course(self, course_id: str) -> list[str]:
        """The progress, enrolments, lessons, review rows and the course go together or not at all.

        Answers the IDs of the pictures removed, whose files the caller deletes."""
        draft = await self.draft_of(course_id)
        if draft is not None:
            await self.delete_course(draft.id)
        async with self._sessions.begin() as session:
            enrolments = select(Enrolment.id).where(Enrolment.course_id == course_id)
            await session.execute(delete(LessonProgress).where(LessonProgress.enrolment_id.in_(enrolments)))
            await session.execute(delete(Enrolment).where(Enrolment.course_id == course_id))
            lessons = select(Lesson.id).where(Lesson.course_id == course_id)
            await session.execute(delete(LessonResource).where(LessonResource.lesson_id.in_(lessons)))
            await session.execute(delete(Lesson).where(Lesson.course_id == course_id))
            images = list(await session.scalars(select(Image.id).where(Image.course_id == course_id)))
            await session.execute(delete(Image).where(Image.course_id == course_id))
            await session.execute(delete(Topic).where(Topic.course_id == course_id))
            await session.execute(delete(ImportJob).where(ImportJob.course_id == course_id))
            await session.execute(delete(Rating).where(Rating.target_kind == "course", Rating.target_id == course_id))
            await session.execute(delete(ReviewEvent).where(ReviewEvent.course_id == course_id))
            await session.execute(delete(CourseReviewer).where(CourseReviewer.course_id == course_id))
            await session.execute(delete(Course).where(Course.id == course_id))
        return images

    async def draft_of(self, course_id: str) -> Course | None:
        found = await self.find(Course, Course.draft_of == course_id)
        return found[0] if found else None

    async def add_draft(self, draft: Course, topics: list[Topic], lessons: list[Lesson],
                        links: list[LessonResource]) -> None:
        async with self._sessions.begin() as session:
            session.add(draft)
            await session.flush()
            session.add_all([*topics, *lessons])
            await session.flush()
            session.add_all(links)

    async def publish(self, course_id: str, draft_id: str, version: int, event: ReviewEvent) -> None:
        """Apply the draft, if any, and put the course in the catalog, all in one transaction.

        A lesson copied from a live one keeps the live ID, so learners' progress on it stays."""
        async with self._sessions.begin() as session:
            course = await session.get(Course, course_id)
            if draft_id:
                draft = await session.get(Course, draft_id)
                course.title, course.description = draft.title, draft.description
                course.category_id = draft.category_id
                live = {lesson.id: lesson for lesson in await session.scalars(
                    select(Lesson).where(Lesson.course_id == course_id))}
                # Nothing refers to a topic but its lessons, so the draft's topics simply replace the live ones.
                await session.execute(delete(Topic).where(Topic.course_id == course_id))
                await session.execute(update(Topic).where(Topic.course_id == draft_id).values(course_id=course_id))
                for lesson in await session.scalars(select(Lesson).where(Lesson.course_id == draft_id)):
                    kept = live.pop(lesson.origin_id, None)
                    if kept is None:
                        lesson.course_id, lesson.origin_id = course_id, ""
                        continue
                    kept.position, kept.title = lesson.position, lesson.title
                    kept.topic_id = lesson.topic_id
                    kept.content = lesson.content
                    used = await session.scalars(
                        select(LessonResource.resource_id).where(LessonResource.lesson_id == lesson.id))
                    await self._link(session, kept.id, list(used))
                    await session.execute(delete(LessonResource).where(LessonResource.lesson_id == lesson.id))
                    await session.delete(lesson)
                for gone in live.values():
                    await session.execute(delete(LessonProgress).where(LessonProgress.lesson_id == gone.id))
                    await session.execute(delete(LessonResource).where(LessonResource.lesson_id == gone.id))
                    await session.delete(gone)
                await session.flush()
                await session.delete(draft)
            course.status_id, course.version = event.to_status_id, version
            session.add(event)

    async def delete_lesson(self, course_id: str, lesson_id: str) -> None:
        """Remove a lesson and renumber the rest of its topic in one transaction."""
        async with self._sessions.begin() as session:
            lesson = await session.get(Lesson, lesson_id)
            await session.execute(delete(LessonProgress).where(LessonProgress.lesson_id == lesson_id))
            await session.execute(delete(LessonResource).where(LessonResource.lesson_id == lesson_id))
            await session.delete(lesson)
            await session.flush()
            await self._renumber(session, Lesson, Lesson.course_id == course_id, Lesson.topic_id == lesson.topic_id)

    async def move_to_topic(self, course_id: str, lesson_id: str, topic_id: str) -> None:
        """Put a lesson last in another topic and close the gap it leaves."""
        async with self._sessions.begin() as session:
            lesson = await session.get(Lesson, lesson_id)
            old = lesson.topic_id
            lesson.position = await session.scalar(select(func.count()).select_from(Lesson).where(
                Lesson.course_id == course_id, Lesson.topic_id == topic_id))
            lesson.topic_id = topic_id
            await session.flush()
            await self._renumber(session, Lesson, Lesson.course_id == course_id, Lesson.topic_id == old)

    async def delete_topic(self, course_id: str, topic_id: str) -> None:
        async with self._sessions.begin() as session:
            await session.execute(delete(Topic).where(Topic.id == topic_id))
            await self._renumber(session, Topic, Topic.course_id == course_id)

    @staticmethod
    async def _renumber(session, model, *where) -> None:
        for position, item in enumerate(await session.scalars(select(model).where(*where).order_by(model.position))):
            item.position = position

    async def swap_positions(self, model, first, second) -> None:
        """Exchange the places of two lessons or two topics in one transaction."""
        async with self._sessions.begin() as session:
            await session.execute(update(model).where(model.id == first.id).values(position=second.position))
            await session.execute(update(model).where(model.id == second.id).values(position=first.position))

    async def transition(self, action: str, from_status_id: str, roles: set[str]) -> StatusTransition | None:
        """The move that action makes from that status for one of the roles, if any."""
        found = await self.find(StatusTransition, StatusTransition.action == action,
                                StatusTransition.from_status_id == from_status_id,
                                StatusTransition.role.in_(roles), order=StatusTransition.sort)
        return found[0] if found else None

    async def transitions_from(self, status_id: str) -> list[StatusTransition]:
        return await self.find(StatusTransition, StatusTransition.from_status_id == status_id,
                               order=StatusTransition.sort)

    async def apply_move(self, course_id: str, from_status_id: str, event: ReviewEvent) -> bool:
        """Change the status and record the event together, only if the course is still in the from-status."""
        async with self._sessions.begin() as session:
            result = await session.execute(update(Course).where(Course.id == course_id, Course.status_id == from_status_id)
                                           .values(status_id=event.to_status_id))
            if result.rowcount == 0:
                return False
            session.add(event)
            return True

    async def events_of(self, course_id: str) -> list[ReviewEvent]:
        """The course's review events, newest first."""
        return await self.find(ReviewEvent, ReviewEvent.course_id == course_id, order=ReviewEvent.created_at.desc())

    async def latest_feedback(self, course_ids: list[str]) -> dict[str, str]:
        """The text of each course's newest event that has feedback; a course with none is absent."""
        if not course_ids:
            return {}
        events = await self.find(ReviewEvent, ReviewEvent.course_id.in_(course_ids), ReviewEvent.feedback != "",
                                 order=ReviewEvent.created_at.desc())
        found: dict[str, str] = {}
        for event in events:
            found.setdefault(event.course_id, event.feedback)
        return found

    async def reviewers_of(self, course_id: str) -> list[CourseReviewer]:
        return await self.find(CourseReviewer, CourseReviewer.course_id == course_id)

    async def is_reviewer(self, reviewer_id: str, course_id: str) -> bool:
        return bool(await self.find(CourseReviewer, CourseReviewer.course_id == course_id,
                                    CourseReviewer.reviewer_id == reviewer_id))

    async def assigned_course_ids(self, reviewer_id: str) -> list[str]:
        return [row.course_id for row in await self.find(CourseReviewer, CourseReviewer.reviewer_id == reviewer_id)]

    async def add_reviewer(self, course_id: str, reviewer_id: str) -> None:
        if not await self.is_reviewer(reviewer_id, course_id):
            await self.add(CourseReviewer(course_id=course_id, reviewer_id=reviewer_id))

    async def remove_reviewer(self, course_id: str, reviewer_id: str) -> None:
        await self.remove(CourseReviewer, CourseReviewer.course_id == course_id,
                          CourseReviewer.reviewer_id == reviewer_id)

    async def course_counts_by_status(self) -> dict[str, int]:
        """How many courses are in each status, in one query; a status with none is absent."""
        query = select(Course.status_id, func.count()).where(Course.draft_of == "").group_by(Course.status_id)
        async with self._sessions() as session:
            return {status_id: count for status_id, count in await session.execute(query)}

    async def course_counts_by_category(self) -> dict[str, int]:
        """How many courses each category ID has, an empty ID meaning none; one query."""
        return await self.category_course_counts()

    async def course_created_dates(self) -> list[datetime]:
        """When every course was created."""
        async with self._sessions() as session:
            return list(await session.scalars(select(Course.created_at).where(Course.draft_of == "")))

    async def all_events(self) -> list[ReviewEvent]:
        """Every review event, grouped by course and oldest first within each."""
        query = select(ReviewEvent).order_by(ReviewEvent.course_id, ReviewEvent.created_at)
        async with self._sessions() as session:
            return list(await session.scalars(query))

    async def active_enrolments(self) -> list[Enrolment]:
        """Every enrolment that was not left, in one query."""
        return await self.find(Enrolment, Enrolment.state != "unenrolled")
