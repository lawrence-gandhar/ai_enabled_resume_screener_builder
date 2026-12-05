"""Enrolling in courses, moving through them and marking lessons done."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from ai_kit.errors import Rejected
from service_kit.audit.service import AuditService
from service_kit.columns import new_id
from sqlalchemy.exc import IntegrityError

from app.modules.academy.clock import utc_today
from app.modules.academy.models import Course, Enrolment, Lesson
from app.modules.academy.repository import Repository

# action -> (state it needs, state it leads to); leaving is allowed from every active state
_TRANSITIONS = {"start": ("enrolled", "in_progress"), "pause": ("in_progress", "paused"),
                "resume": ("paused", "in_progress")}


def label(state: str, done: int, total: int) -> str:
    """What the learner sees; Completed is derived, never stored."""
    if state == "paused":
        return "Paused"
    if total and done == total:
        return "Completed"
    return {"enrolled": "Enrolled", "in_progress": "In progress"}[state]


@dataclass(frozen=True)
class LearningRow:
    course: Course
    enrolment: Enrolment
    done: int
    total: int
    label: str


@dataclass(frozen=True)
class Progress:
    enrolment: Enrolment
    done_ids: frozenset[str]
    done: int
    total: int
    label: str


class EnrolmentService:
    def __init__(self, repository: Repository, audit: AuditService,
                 today: Callable[[], date] = utc_today) -> None:
        self._repository, self._audit, self._today = repository, audit, today

    async def enrol(self, learner_id: str, who: str, course_id: str) -> Enrolment | None:
        course = await self._repository.get(Course, course_id)
        if course is None:
            return None
        if course.owner_id == learner_id:
            raise Rejected("own_course")
        existing = await self._repository.enrolment(learner_id, course_id)
        if existing is not None and existing.state != "unenrolled":
            return existing
        if not await self._repository.catalog_visible(course_id, self._today()):
            raise Rejected("not_published")
        if existing is None:
            try:
                await self._repository.add(Enrolment(id=new_id(), learner_id=learner_id, course_id=course_id,
                                                     state="enrolled"))
            except IntegrityError:  # a second request got there first
                return await self._repository.enrolment(learner_id, course_id)
        else:
            done = await self._repository.done_lesson_ids(existing.id)
            await self._repository.change(Enrolment, existing.id, state="in_progress" if done else "enrolled")
        await self._log(who, "enrol", course)
        return await self._repository.enrolment(learner_id, course_id)

    async def start(self, learner_id: str, who: str, course_id: str) -> Enrolment | None:
        return await self._move(learner_id, who, course_id, "start")

    async def pause(self, learner_id: str, who: str, course_id: str) -> Enrolment | None:
        return await self._move(learner_id, who, course_id, "pause")

    async def resume(self, learner_id: str, who: str, course_id: str) -> Enrolment | None:
        return await self._move(learner_id, who, course_id, "resume")

    async def unenrol(self, learner_id: str, who: str, course_id: str) -> Enrolment | None:
        enrolment = await self._repository.active_enrolment(learner_id, course_id)
        if enrolment is None:
            return None
        return await self._change(who, enrolment, "unenrolled", "unenrol")

    async def mark(self, learner_id: str, course_id: str, lesson_id: str, done: bool) -> Enrolment | None:
        enrolment = await self._repository.active_enrolment(learner_id, course_id)
        lesson = await self._repository.get(Lesson, lesson_id) if enrolment is not None else None
        if lesson is None or lesson.course_id != course_id:
            return None
        if enrolment.state == "paused":
            raise Rejected("paused")
        await self._repository.mark_done(enrolment.id, lesson_id, bool(done))
        if done and enrolment.state == "enrolled":
            await self._repository.change(Enrolment, enrolment.id, state="in_progress")
        return await self._repository.get(Enrolment, enrolment.id)

    async def mine(self, learner_id: str) -> list[LearningRow]:
        enrolments = await self._repository.enrolments_of(learner_id)
        totals = await self._repository.lesson_counts([e.course_id for e in enrolments])
        dones = await self._repository.done_counts([e.id for e in enrolments])
        rows = []
        for enrolment in enrolments:
            course = await self._repository.get(Course, enrolment.course_id)
            done, total = dones.get(enrolment.id, 0), totals.get(enrolment.course_id, 0)
            rows.append(LearningRow(course, enrolment, done, total, label(enrolment.state, done, total)))
        return rows

    async def progress(self, learner_id: str, course_id: str) -> Progress | None:
        enrolment = await self._repository.active_enrolment(learner_id, course_id)
        if enrolment is None:
            return None
        lessons = {lesson.id for lesson in await self._repository.lessons_of(course_id)}
        done_ids = frozenset(await self._repository.done_lesson_ids(enrolment.id) & lessons)
        return Progress(enrolment, done_ids, len(done_ids), len(lessons),
                        label(enrolment.state, len(done_ids), len(lessons)))

    async def learner_counts(self, course_ids: list[str]) -> dict[str, int]:
        return await self._repository.learner_counts(course_ids)

    async def enrolled_course_ids(self, learner_id: str) -> set[str]:
        return {e.course_id for e in await self._repository.enrolments_of(learner_id)}

    async def _move(self, learner_id: str, who: str, course_id: str, action: str) -> Enrolment | None:
        enrolment = await self._repository.active_enrolment(learner_id, course_id)
        if enrolment is None:
            return None
        needs, leads_to = _TRANSITIONS[action]
        if enrolment.state != needs:
            raise Rejected("bad_state")
        if action == "pause":
            progress = await self.progress(learner_id, course_id)
            if progress.label == "Completed":
                raise Rejected("bad_state")
        return await self._change(who, enrolment, leads_to, action)

    async def _change(self, who: str, enrolment: Enrolment, state: str, action: str) -> Enrolment:
        await self._repository.change(Enrolment, enrolment.id, state=state)
        await self._log(who, action, await self._repository.get(Course, enrolment.course_id))
        return await self._repository.get(Enrolment, enrolment.id)

    async def _log(self, who: str, action: str, course: Course) -> None:
        await self._audit.record(who, f"enrolment.{action}", course.title, "success", {"course_id": course.id})
