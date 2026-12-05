"""Reading the course statuses; what a status means is in its flags, never in its name."""

from app.modules.academy.models import CourseStatus
from app.modules.academy.repository import Repository


class StatusService:
    def __init__(self, repository: Repository) -> None:
        self._repository = repository

    async def all(self) -> list[CourseStatus]:
        """The active statuses in their order."""
        return await self._repository.find(CourseStatus, CourseStatus.active.is_(True), order=CourseStatus.sort)

    async def get(self, status_id: str) -> CourseStatus:
        """A status by ID, active or not; a missing one is a data error."""
        status = await self._repository.get(CourseStatus, status_id)
        if status is None:
            raise LookupError(f"course status {status_id!r} does not exist")
        return status

    async def map(self) -> dict[str, CourseStatus]:
        """Every status by ID, for pages that show many courses; a missing ID raises KeyError, a LookupError."""
        return await self._repository.status_map()

    async def initial(self) -> CourseStatus:
        """The status a new course starts in."""
        found = await self._repository.find(CourseStatus, CourseStatus.is_initial.is_(True))
        if not found:
            raise LookupError("no course status is flagged as initial")
        return found[0]

    async def awaiting_ids(self) -> set[str]:
        """The IDs of the statuses that mean a course is waiting for a reviewer."""
        found = await self._repository.find(CourseStatus, CourseStatus.awaiting_review.is_(True))
        return {status.id for status in found}
