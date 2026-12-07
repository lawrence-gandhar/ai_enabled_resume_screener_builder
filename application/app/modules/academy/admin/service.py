"""What the Admin sees of every course; moving one between statuses is the reviews' job."""

from dataclasses import dataclass
from datetime import date, datetime
from typing import Callable

from ai_kit.errors import Rejected

from service_kit.audit.service import AuditService

from ai_kit.files import FileStore
from app.module import CourseProgress, ExamGateway
from app.modules.academy import authors
from app.modules.academy.categories.service import CategoryService
from app.modules.academy.clock import utc_today
from app.modules.academy.learning.service import label
from app.modules.academy.models import Course, CourseStatus, Lesson
from app.modules.academy.ratings.service import RatingService, Summary
from app.modules.academy.repository import Repository
from app.modules.academy.statuses.service import StatusService

FORMER = "Former staff member"


@dataclass(frozen=True)
class AdminCourse:
    course: Course
    status: CourseStatus
    author: str
    lessons: int
    learners: int
    rating: Summary
    category: str
    window: str


@dataclass(frozen=True)
class CourseFilters:
    text: str = ""
    status_id: str = ""
    category_id: str = ""
    author_id: str = ""
    waiting: bool = False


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
    status: CourseStatus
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
    def __init__(self, repository: Repository, audit: AuditService, exams: ExamGateway,
                 statuses: StatusService, categories: CategoryService, images: FileStore, today: Callable[[], date] = utc_today) -> None:
        self._repository, self._audit, self._exams, self._statuses = repository, audit, exams, statuses
        self._images = images
        self._categories, self._today = categories, today
        self._ratings = RatingService(repository, audit)

    async def courses(self, filters: CourseFilters = CourseFilters()) -> list[AdminCourse]:
        wanted = await self._statuses.awaiting_ids() if filters.waiting else None
        if filters.status_id:
            wanted = {filters.status_id} if wanted is None else wanted & {filters.status_id}
        courses = await self._repository.courses_matching(filters.text, wanted, filters.category_id, filters.author_id)
        ids = [c.id for c in courses]
        names = await self._names()
        statuses = await self._statuses.map()
        lessons = await self._repository.lesson_counts(ids)
        learners = await self._repository.learner_counts(ids)
        ratings = await self._ratings.summaries("course", ids)
        categories = await self._categories.labels()
        windows = await self._repository.windows(self._today())
        return [AdminCourse(c, statuses[c.status_id], names.get(c.owner_id, FORMER), lessons.get(c.id, 0), learners.get(c.id, 0),
                            ratings[c.id], categories.get(c.category_id, ""), windows[c.id])
                for c in courses]

    async def delete(self, who: str, course_id: str) -> bool:
        """Remove a course nobody is enrolled in; the Admin unpublishes one that has learners."""
        course = await self._repository.get(Course, course_id)
        if course is None or course.draft_of:
            return False
        if await self._repository.has_learners(course_id):
            raise Rejected("has_learners")
        for image_id in await self._repository.delete_course(course_id):
            self._images.delete(image_id)
        await self._audit.record(who, "course.delete", course.title, "success", {"course_id": course.id})
        return True

    async def detail(self, course_id: str) -> AdminDetail | None:
        course = await self._repository.get(Course, course_id)
        if course is None or course.draft_of:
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
        return AdminDetail(course, await self._statuses.get(course.status_id), names.get(course.owner_id, FORMER), lessons, learners, comments, summary)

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
        statuses = await self._statuses.map()
        in_catalog = sum(statuses[c.status_id].in_catalog for c in courses)
        return Overview(len(courses), in_catalog, learners, completions)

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
        return await authors.names(self._exams)
