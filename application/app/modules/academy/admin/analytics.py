"""The figures the Admin's Analytics page shows, worked out from a few grouped queries."""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Callable

from app.modules.academy.categories.service import CategoryService
from app.modules.academy.clock import utc_today
from app.modules.academy.learning.service import label
from app.modules.academy.models import ReviewEvent
from app.modules.academy.repository import Repository
from app.modules.academy.statuses.service import StatusService

WEEKS = 8
TOP = 5
UNCATEGORISED = "No category"


@dataclass(frozen=True)
class Count:
    label: str
    value: int


@dataclass(frozen=True)
class TopCourse:
    id: str
    title: str
    learners: int
    completions: int


@dataclass(frozen=True)
class Analytics:
    courses: int
    in_catalog: int
    waiting: int
    learners: int
    completions: int
    average_review: timedelta | None
    by_status: list[Count]
    by_category: list[Count]
    weekly: list[Count]
    top: list[TopCourse]


def review_durations(events: list[ReviewEvent], owner_id: str, awaiting: set[str]) -> list[timedelta]:
    """How long each review of one course took, from the events oldest first.

    A review starts when the course enters an awaiting status and ends at the next move out of one;
    a move by the author is a withdrawal, not a review, and a review still open is left out.
    """
    started, found = None, []
    for event in events:
        if event.to_status_id in awaiting and event.from_status_id not in awaiting:
            started = event.created_at
        elif (started is not None and event.from_status_id in awaiting and event.to_status_id not in awaiting
              and event.actor_id != owner_id):
            found.append(event.created_at - started)
            started = None
    return found


def week_starts(today: date) -> list[date]:
    """The Mondays of the last eight weeks, ending with this week, oldest first."""
    monday = today - timedelta(days=today.weekday())
    return [monday - timedelta(weeks=back) for back in range(WEEKS - 1, -1, -1)]


class AnalyticsService:
    def __init__(self, repository: Repository, statuses: StatusService, categories: CategoryService,
                 today: Callable[[], date] = utc_today) -> None:
        self._repository, self._statuses, self._categories, self._today = repository, statuses, categories, today

    async def report(self) -> Analytics:
        courses = await self._repository.all_courses()
        statuses = await self._statuses.all()
        by_status = await self._repository.course_counts_by_status()
        everything = await self._statuses.map()
        awaiting = await self._statuses.awaiting_ids()
        enrolments = await self._repository.active_enrolments()
        totals = await self._repository.lesson_counts([c.id for c in courses])
        dones = await self._repository.done_counts([e.id for e in enrolments])
        finished = {e.id: label(e.state, dones.get(e.id, 0), totals.get(e.course_id, 0)) == "Completed"
                    for e in enrolments}
        return Analytics(
            courses=len(courses),
            in_catalog=sum(count for sid, count in by_status.items() if everything[sid].in_catalog),
            waiting=sum(count for sid, count in by_status.items() if sid in awaiting),
            learners=len(enrolments), completions=sum(finished.values()),
            average_review=await self._average_review(courses, awaiting),
            by_status=[Count(s.label, by_status.get(s.id, 0)) for s in statuses],
            by_category=await self._by_category(),
            weekly=await self._weekly(),
            top=self._top(courses, enrolments, finished))

    async def _by_category(self) -> list[Count]:
        labels = await self._categories.labels()
        counts = await self._repository.course_counts_by_category()
        merged: dict[str, int] = {}
        for cid, value in counts.items():
            label = labels.get(cid, UNCATEGORISED)
            merged[label] = merged.get(label, 0) + value
        return sorted((Count(label, value) for label, value in merged.items()), key=lambda c: (-c.value, c.label))

    async def _weekly(self) -> list[Count]:
        weeks = week_starts(self._today())
        buckets = dict.fromkeys(weeks, 0)
        for created in await self._repository.course_created_dates():
            monday = created.date() - timedelta(days=created.weekday())
            if monday in buckets:
                buckets[monday] += 1
        return [Count(f"{monday:%d %b}", buckets[monday]) for monday in weeks]

    async def _average_review(self, courses, awaiting: set[str]) -> timedelta | None:
        owners = {c.id: c.owner_id for c in courses}
        grouped: dict[str, list[ReviewEvent]] = {}
        for event in await self._repository.all_events():
            grouped.setdefault(event.course_id, []).append(event)
        taken = [d for cid, events in grouped.items() for d in review_durations(events, owners.get(cid, ""), awaiting)]
        return sum(taken, timedelta()) / len(taken) if taken else None

    @staticmethod
    def _top(courses, enrolments, finished: dict[str, bool]) -> list[TopCourse]:
        learners: dict[str, int] = {}
        completions: dict[str, int] = {}
        for e in enrolments:
            learners[e.course_id] = learners.get(e.course_id, 0) + 1
            completions[e.course_id] = completions.get(e.course_id, 0) + finished[e.id]
        taught = sorted((c for c in courses if c.id in learners), key=lambda c: (-learners[c.id], c.title))[:TOP]
        return [TopCourse(c.id, c.title, learners[c.id], completions[c.id]) for c in taught]
