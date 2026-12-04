"""Rating courses and the resources used in them, and reading the results."""

from dataclasses import dataclass
from datetime import datetime

from ai_kit.errors import Rejected
from service_kit.audit.service import AuditService
from service_kit.columns import new_id
from sqlalchemy.exc import IntegrityError

from app.modules.academy.models import Course, Rating, Resource
from app.modules.academy.repository import Repository


def average(total: int, count: int) -> str:
    """The mean to one decimal, half up; empty when nothing is rated."""
    if not count:
        return ""
    tenths = (total * 20 + count) // (2 * count)  # round(total * 10 / count), half up, in integers
    return f"{tenths // 10}.{tenths % 10}"


def text(total: int, count: int) -> str:
    return f"{average(total, count)} ({count})" if count else "No ratings yet"


@dataclass(frozen=True)
class Summary:
    total: int
    count: int

    @property
    def text(self) -> str:
        return text(self.total, self.count)


@dataclass(frozen=True)
class Comment:
    rater_id: str
    stars: int
    comment: str
    when: datetime


class RatingService:
    def __init__(self, repository: Repository, audit: AuditService) -> None:
        self._repository, self._audit = repository, audit

    async def can_rate_course(self, rater_id: str, course_id: str) -> bool:
        return await self._course_for(rater_id, course_id) is not None

    async def can_rate_resource(self, rater_id: str, course_id: str, resource_id: str) -> bool:
        return await self._resource_for(rater_id, course_id, resource_id) is not None

    async def rate_course(self, rater_id: str, who: str, course_id: str, stars: int, comment: str) -> Rating | None:
        course = await self._course_for(rater_id, course_id)
        if course is None:
            return None
        return await self._save(rater_id, who, "course", course.id, course.title, stars, comment)

    async def rate_resource(self, rater_id: str, who: str, course_id: str, resource_id: str, stars: int,
                            comment: str) -> Rating | None:
        resource = await self._resource_for(rater_id, course_id, resource_id)
        if resource is None:
            return None
        return await self._save(rater_id, who, "resource", resource.id, resource.title, stars, comment)

    async def mine(self, rater_id: str, kind: str, target_id: str) -> Rating | None:
        return await self._repository.rating(rater_id, kind, target_id)

    async def summaries(self, kind: str, target_ids: list[str]) -> dict[str, Summary]:
        totals = await self._repository.rating_totals(kind, target_ids)
        return {target: Summary(*totals.get(target, (0, 0))) for target in target_ids}

    async def comments(self, owner_id: str, kind: str, target_id: str) -> list[Comment] | None:
        """Everything raters wrote, for the course's author or the resource's owner only."""
        model = {"course": Course, "resource": Resource}.get(kind)
        target = await self._repository.get(model, target_id) if model is not None else None
        if target is None or target.owner_id != owner_id:
            return None
        return [Comment(r.rater_id, r.stars, r.comment, r.updated_at)
                for r in await self._repository.ratings_for(kind, target_id)]

    async def _course_for(self, rater_id: str, course_id: str) -> Course | None:
        """The course if the person enrolled in it at any time and did not write it."""
        course = await self._repository.get(Course, course_id)
        if course is None or course.owner_id == rater_id:
            return None
        return course if await self._repository.enrolment(rater_id, course_id) is not None else None

    async def _resource_for(self, rater_id: str, course_id: str, resource_id: str) -> Resource | None:
        """The resource if the person joined a course with a lesson for it and does not own it."""
        if await self._course_for(rater_id, course_id) is None:
            return None
        resource = await self._repository.get(Resource, resource_id)
        if resource is None or resource.owner_id == rater_id:
            return None
        return resource if await self._repository.lesson_uses(course_id, resource_id) else None

    async def _save(self, rater_id: str, who: str, kind: str, target_id: str, title: str, stars: int,
                    comment: str) -> Rating:
        if isinstance(stars, bool) or not isinstance(stars, int) or not 1 <= stars <= 5:
            raise Rejected("bad_stars")
        values = {"stars": stars, "comment": comment.strip()}
        existing = await self._repository.rating(rater_id, kind, target_id)
        if existing is None:
            try:
                await self._repository.add(Rating(id=new_id(), rater_id=rater_id, target_kind=kind,
                                                  target_id=target_id, **values))
            except IntegrityError:  # a second request got there first
                existing = await self._repository.rating(rater_id, kind, target_id)
                await self._repository.change(Rating, existing.id, **values)
        else:
            await self._repository.change(Rating, existing.id, **values)
        await self._audit.record(who, "rating.save", title, "success", {"kind": kind, "target_id": target_id})
        return await self._repository.rating(rater_id, kind, target_id)
