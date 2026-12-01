"""Requirements as other modules may read them."""

from app.module import RequirementInfo
from app.modules.resume_builder.models import Requirement
from app.modules.resume_builder.repository import Repository


def _info(row: Requirement) -> RequirementInfo:
    return RequirementInfo(row.id, row.title, row.description, tuple(row.must_have), tuple(row.nice_to_have),
                           row.pass_score)


class Directory:
    def __init__(self, repository: Repository) -> None:
        self._repository = repository

    async def list(self) -> list[RequirementInfo]:
        rows = await self._repository.find(Requirement, order=Requirement.created_at.desc())
        return [_info(row) for row in rows]

    async def find(self, requirement_id: str) -> RequirementInfo | None:
        row = await self._repository.get(Requirement, requirement_id)
        return _info(row) if row else None
