"""Moving courses between statuses by the transition rows, and who reviews them."""

from dataclasses import dataclass
from datetime import date, datetime

from ai_kit.errors import Rejected
from app.module import ExamGateway

from app.modules.academy import authors
from app.modules.academy.models import Course, CourseStatus, ReviewEvent, StatusTransition
from app.modules.academy.repository import Repository
from app.modules.academy.statuses.service import StatusService

ADMIN_ACTOR = "admin"


@dataclass(frozen=True)
class Action:
    key: str
    label: str
    needs_feedback: bool


@dataclass(frozen=True)
class Event:
    when: datetime
    who: str
    action_label: str
    from_label: str
    to_label: str
    to_tone: str
    feedback: str


@dataclass(frozen=True)
class Reviewer:
    id: str
    name: str


class ReviewService:
    def __init__(self, repository: Repository, statuses: StatusService, audit, exams: ExamGateway) -> None:
        self._repository = repository
        self._statuses = statuses
        self._audit = audit
        self._exams = exams

    async def roles(self, course: Course, viewer: str | None, admin: bool) -> set[str]:
        """What the person is to this course: the Admin is admin and reviewer; staff are its author or reviewer."""
        if course.owner_id == authors.ADMIN:
            return set()  # the Admin publishes their own courses; there is no review
        if admin:
            return {"admin", "reviewer"}
        if viewer is None:
            return set()
        if course.owner_id == viewer:
            return {"author"}
        return {"reviewer"} if await self._repository.is_reviewer(viewer, course.id) else set()

    async def actions(self, course: Course, viewer: str | None, admin: bool) -> list[Action]:
        """The moves the person may make now, once each, in order; submit's lesson check is made on the move."""
        roles = await self.roles(course, viewer, admin)
        found: dict[str, Action] = {}
        for row in await self._repository.transitions_from(course.status_id):
            if row.role in roles:
                found.setdefault(row.action, Action(row.action, row.label, row.needs_feedback))
        return list(found.values())

    async def move(self, course_id: str, *, viewer: str | None, admin: bool, who: str, action: str,
                   feedback: str = "") -> Course | None:
        course = await self._repository.get(Course, course_id)
        if course is None:
            return None
        row = await self._repository.transition(action, course.status_id, await self.roles(course, viewer, admin))
        if row is None:
            raise Rejected("bad_action")
        feedback = feedback.strip()
        if row.needs_feedback and not feedback:
            raise Rejected("needs_feedback")
        if action == "submit" and not await self._repository.lesson_counts([course.id]):
            raise Rejected("no_lessons")
        event = ReviewEvent(course_id=course.id, actor_id=ADMIN_ACTOR if admin else viewer, action=action,
                            from_status_id=course.status_id, to_status_id=row.to_status_id, feedback=feedback)
        if not await self._repository.apply_move(course.id, course.status_id, event):
            raise Rejected("bad_action")
        await self._log(who, f"course.{action}", course)
        return await self._repository.get(Course, course.id)

    async def timeline(self, course_id: str) -> list[Event]:
        """The course's history, newest first, with people's names."""
        names = dict(await self._exams.staff_members())
        statuses = await self._statuses.map()
        labels = await self._action_labels()
        return [Event(event.created_at, self._name(event.actor_id, names), labels.get(event.action, event.action.capitalize()),
                      self._status_label(statuses, event.from_status_id),
                      self._status_label(statuses, event.to_status_id), self._status_tone(statuses, event.to_status_id),
                      event.feedback)
                for event in await self._repository.events_of(course_id)]

    async def latest_feedback(self, course_ids: list[str]) -> dict[str, str]:
        return await self._repository.latest_feedback(course_ids)

    async def reviewers(self, course_id: str) -> list[Reviewer]:
        names = dict(await self._exams.staff_members())
        return [Reviewer(row.reviewer_id, names.get(row.reviewer_id, "Former staff member"))
                for row in await self._repository.reviewers_of(course_id)]

    async def assign(self, who: str, course_id: str, reviewer_id: str) -> bool:
        course = await self._repository.get(Course, course_id)
        if course is None:
            return False
        if course.owner_id == authors.ADMIN or reviewer_id == course.owner_id or reviewer_id not in dict(await self._exams.staff_members()):
            raise Rejected("bad_reviewer")
        await self._repository.add_reviewer(course_id, reviewer_id)
        await self._log(who, "course.reviewers", course)
        return True

    async def unassign(self, who: str, course_id: str, reviewer_id: str) -> bool:
        course = await self._repository.get(Course, course_id)
        if course is None:
            return False
        await self._repository.remove_reviewer(course_id, reviewer_id)
        await self._log(who, "course.reviewers", course)
        return True

    async def assigned_to(self, reviewer_id: str) -> list[tuple[Course, CourseStatus]]:
        """The courses the person reviews with their statuses, newest first."""
        statuses = await self._statuses.map()
        courses = [await self._repository.get(Course, course_id)
                   for course_id in await self._repository.assigned_course_ids(reviewer_id)]
        courses = sorted((c for c in courses if c is not None), key=lambda c: c.created_at, reverse=True)
        return [(course, statuses[course.status_id]) for course in courses]

    async def set_dates(self, who: str, course_id: str, starts_on: date | None, ends_on: date | None) -> Course | None:
        course = await self._repository.get(Course, course_id)
        if course is None:
            return None
        if starts_on and ends_on and ends_on < starts_on:
            raise Rejected("bad_dates")
        await self._repository.change(Course, course_id, starts_on=starts_on, ends_on=ends_on)
        await self._log(who, "course.dates", course)
        return await self._repository.get(Course, course_id)

    async def _action_labels(self) -> dict[str, str]:
        rows = await self._repository.find(StatusTransition, order=StatusTransition.sort)
        labels: dict[str, str] = {}
        for row in rows:
            labels.setdefault(row.action, row.label)
        return labels

    @staticmethod
    def _name(actor_id: str, names: dict[str, str]) -> str:
        if actor_id == ADMIN_ACTOR:
            return "Admin"
        return names.get(actor_id, "Former staff member")

    @staticmethod
    def _status_label(statuses: dict[str, CourseStatus], status_id: str) -> str:
        status = statuses.get(status_id)
        return status.label if status is not None else ""

    @staticmethod
    def _status_tone(statuses: dict[str, CourseStatus], status_id: str) -> str:
        status = statuses.get(status_id)
        return status.tone if status is not None else ""

    async def _log(self, who: str, action: str, course: Course) -> None:
        await self._audit.record(who, action, course.title, "success", {"course_id": course.id})
