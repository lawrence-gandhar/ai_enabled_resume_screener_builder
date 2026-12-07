"""Study documents: which ones staff may see, and handing them out."""

from __future__ import annotations

from service_kit.audit.service import AuditService

from app.module import ExamGateway, RequirementDirectory, StudyDocument
from app.modules.staff_learning.models import StaffDocumentVisible
from app.modules.staff_learning.repository import Repository


class MaterialService:
    def __init__(self, gateway: ExamGateway, repository: Repository, requirements: RequirementDirectory,
                 audit: AuditService) -> None:
        self._gateway, self._repository, self._requirements, self._audit = gateway, repository, requirements, audit

    async def _flagged(self) -> set[str]:
        return {row.document_id for row in await self._repository.find(StaffDocumentVisible)}

    async def visible(self, requirement_id: str) -> list[StudyDocument]:
        if await self._requirements.find(requirement_id) is None:
            return []
        flagged = await self._flagged()
        return [d for d in await self._gateway.documents([requirement_id]) if d.id in flagged]

    async def set_visible(self, actor: str, document_ids: list[str]) -> None:
        await self._repository.replace_visible(list(dict.fromkeys(document_ids)))
        await self._audit.record(actor, "material.visibility", "study documents", "success",
                                 {"count": len(set(document_ids))})

    async def download(self, document_id: str) -> tuple[str, bytes] | None:
        if document_id not in await self._flagged():
            return None
        linked = [r.id for r in await self._requirements.list()]
        if document_id not in {d.id for d in await self._gateway.documents(linked)}:
            return None
        return await self._gateway.document_file(document_id)
