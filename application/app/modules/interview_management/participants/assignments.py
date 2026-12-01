"""Who takes which requirement's test. An assignment's ID is the participant's link."""

from __future__ import annotations

from service_kit.audit.service import AuditService
from service_kit.errors import AppError, ErrorCode

from app.module import RequirementDirectory, RequirementInfo
from app.modules.interview_management.models import Assignment, Participant
from app.modules.interview_management.repository import Repository
from app.modules.interview_management.settings import InterviewSettings


class AssignmentService:
    def __init__(self, repository: Repository, requirements: RequirementDirectory, audit: AuditService,
                 settings: InterviewSettings | None = None) -> None:
        self._repository, self._requirements = repository, requirements
        self._audit, self._settings = audit, settings

    async def requirement(self, requirement_id: str) -> RequirementInfo:
        found = await self._requirements.find(requirement_id)
        if found is None:
            raise AppError(ErrorCode.NOT_FOUND, "That requirement no longer exists", 404)
        return found

    def link(self, assignment_id: str) -> str:
        """For the Admin application only: the portal has no settings and makes no links."""
        return f"{self._settings.portal_url.rstrip('/')}/tests/{assignment_id}"

    async def for_requirement(self, requirement_id: str) -> list[tuple[Assignment, Participant]]:
        """By participant name."""
        people = {p.id: p for p in await self._repository.find(Participant)}
        found = [(a, people[a.participant_id]) for a in await self._of(requirement_id) if a.participant_id in people]
        return sorted(found, key=lambda pair: (pair[1].name.casefold(), pair[1].username))

    async def for_participant(self, participant_id: str) -> list[tuple[Assignment, RequirementInfo]]:
        """Newest first. Deleted requirements are left out."""
        existing = {r.id: r for r in await self._requirements.list()}
        mine = await self._repository.find(
            Assignment, Assignment.participant_id == participant_id, order=Assignment.created_at.desc())
        return [(a, existing[a.requirement_id]) for a in mine if a.requirement_id in existing]

    async def open(self, participant_id: str, assignment_id: str) -> RequirementInfo | None:
        """The requirement behind a link, only for the participant it was made for."""
        assignment = await self._repository.get(Assignment, assignment_id)
        if assignment is None or assignment.participant_id != participant_id:
            return None
        return await self._requirements.find(assignment.requirement_id)

    async def counts(self) -> dict[str, int]:
        """Participants per existing requirement."""
        existing = {r.id for r in await self._requirements.list()}
        counts: dict[str, int] = {}
        for assignment in await self._repository.find(Assignment):
            if assignment.requirement_id in existing:
                counts[assignment.requirement_id] = counts.get(assignment.requirement_id, 0) + 1
        return counts

    async def set_for_requirement(self, actor: str, requirement_id: str, shown: list[str],
                                  chosen: list[str]) -> None:
        """Assign the chosen participants and remove the other shown ones. Those not shown stay as they are."""
        requirement = await self.requirement(requirement_id)
        scope = {p.id for p in await self._repository.find(Participant)} & set(shown)
        current = {a.participant_id for a in await self._of(requirement_id)} & scope
        wanted = scope & set(chosen)
        added, removed = wanted - current, current - wanted
        if not added and not removed:
            return
        await self._repository.change_assignments(requirement_id, added, removed)
        await self._audit.record(actor, "participant.assign", requirement.title, "success",
                                 {"requirement_id": requirement_id, "added": len(added), "removed": len(removed)})

    async def _of(self, requirement_id: str) -> list[Assignment]:
        return await self._repository.find(Assignment, Assignment.requirement_id == requirement_id)
