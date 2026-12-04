"""What the Admin sees of every course, and unpublishing or republishing one."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from service_kit.audit.service import AuditService

from app.module import CourseProgress, ExamGateway
from app.modules.academy.learning.service import label
from app.modules.academy.models import Course, Lesson
from app.modules.academy.ratings.service import RatingService, Summary
from app.modules.academy.repository import Repository

FORMER = "Former staff member"


@dataclass(frozen=True)
class AdminCourse:
    course: Course
    author: str
    lessons: int
    learners: int
    rating: Summary


@dataclass(frozen=True)
class LearnerRow:
    name: str
    state: str
    done: int
    total: int


@dataclass(frozen=True)
class CommentRow:
    name: str
    stars: int
    comment: str
    when: datetime


@dataclass(frozen=True)
class AdminDetail:
    course: Course
    author: str
    lessons: list[Lesson]
    learners: list[LearnerRow]
    comments: list[CommentRow]
    rating: Summary


@dataclass(frozen=True)
class Overview:
    courses: int
    published: int
    learners: int
    completions: int


def _state(state: str, done: int, total: int) -> str:
    return "Left" if state == "unenrolled" else label(state, done, total)


class AdminService:
    def __init__(self, repository: Repository, audit: AuditService, exams: ExamGateway) -> None:
        self._repository, self._audit, self._exams = repository, audit, exams
        self._ratings = RatingService(repository, audit)

    async def courses(self) -> list[AdminCourse]:
        courses = await self._repository.all_courses()
        ids = [c.id for c in courses]
        names = await self._names()
        lessons = await self._repository.lesson_counts(ids)
        learners = await self._repository.learner_counts(ids)
        ratings = await self._ratings.summaries("course", ids)
        return [AdminCourse(c, names.get(c.owner_id, FORMER), lessons.get(c.id, 0), learners.get(c.id, 0), ratings[c.id])
                for c in courses]

    async def detail(self, course_id: str) -> AdminDetail | None:
        course = await self._repository.get(Course, course_id)
        if course is None:
            return None
        names = await self._names()
        lessons = await self._repository.lessons_of(course_id)
        enrolments = await self._repository.enrolments_for_course(course_id)
        dones = await self._repository.done_counts([e.id for e in enrolments])
        learners = [LearnerRow(names.get(e.learner_id, FORMER), _state(e.state, dones.get(e.id, 0), len(lessons)),
                               dones.get(e.id, 0), len(lessons)) for e in enrolments]
        ratings = await self._repository.ratings_for("course", course_id)
        comments = [CommentRow(names.get(r.rater_id, FORMER), r.stars, r.comment, r.updated_at) for r in ratings]
        summary = (await self._ratings.summaries("course", [course_id]))[course_id]
        return AdminDetail(course, names.get(course.owner_id, FORMER), lessons, learners, comments, summary)

    async def unpublish(self, who: str, course_id: str) -> Course | None:
        return await self._set(who, course_id, "draft", True, "course.admin_unpublish",
                               lambda course: course.status == "published")

    async def republish(self, who: str, course_id: str) -> Course | None:
        return await self._set(who, course_id, "published", False, "course.admin_republish",
                               lambda course: course.locked)

    async def overview(self) -> Overview:
        courses = await self._repository.all_courses()
        totals = await self._repository.lesson_counts([c.id for c in courses])
        learners = completions = 0
        for course in courses:
            for enrolment in await self._repository.enrolments_for_course(course.id):
                if enrolment.state == "unenrolled":
                    continue
                learners += 1
                done = (await self._repository.done_counts([enrolment.id])).get(enrolment.id, 0)
                completions += label(enrolment.state, done, totals.get(course.id, 0)) == "Completed"
        return Overview(len(courses), sum(c.status == "published" for c in courses), learners, completions)

    async def courses_of(self, participant_id: str) -> list[CourseProgress]:
        enrolments = await self._repository.enrolments_all(participant_id)
        totals = await self._repository.lesson_counts([e.course_id for e in enrolments])
        dones = await self._repository.done_counts([e.id for e in enrolments])
        names = await self._names()
        rows = []
        for enrolment in enrolments:
            course = await self._repository.get(Course, enrolment.course_id)
            done, total = dones.get(enrolment.id, 0), totals.get(enrolment.course_id, 0)
            rows.append(CourseProgress(course.title, names.get(course.owner_id, FORMER),
                                       _state(enrolment.state, done, total), done, total))
        return rows

    async def _names(self) -> dict[str, str]:
        return dict(await self._exams.staff_members())

    async def _set(self, who: str, course_id: str, status: str, locked: bool, action: str,
                   allowed: Callable[[Course], bool]) -> Course | None:
        course = await self._repository.get(Course, course_id)
        if course is None:
            return None
        if not allowed(course):  # a repeat or a hand-made request: nothing changes and nothing is audited
            return course
        await self._repository.change(Course, course_id, status=status, locked=locked)
        await self._audit.record(who, action, course.title, "success", {"course_id": course_id})
        return await self._repository.get(Course, course_id)
