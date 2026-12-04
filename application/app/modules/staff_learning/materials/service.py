"""Study documents: which ones staff may see, and handing them out."""

from __future__ import annotations

from service_kit.audit.service import AuditService

from app.module import ExamGateway, StudyDocument
from app.modules.staff_learning.domains.service import DomainService
from app.modules.staff_learning.models import StaffDocumentVisible
from app.modules.staff_learning.repository import Repository


class MaterialService:
    def __init__(self, gateway: ExamGateway, repository: Repository, domains: DomainService,
                 audit: AuditService) -> None:
        self._gateway, self._repository, self._domains, self._audit = gateway, repository, domains, audit

    async def _flagged(self) -> set[str]:
        return {row.document_id for row in await self._repository.find(StaffDocumentVisible)}

    async def visible(self, domain_key: str) -> list[StudyDocument]:
        domain = await self._domains.find(domain_key)
        if domain is None:
            return []
        flagged = await self._flagged()
        return [d for d in await self._gateway.documents(domain.requirement_ids) if d.id in flagged]

    async def set_visible(self, actor: str, document_ids: list[str]) -> None:
        await self._repository.replace_visible(list(dict.fromkeys(document_ids)))
        await self._audit.record(actor, "material.visibility", "study documents", "success",
                                 {"count": len(set(document_ids))})

    async def download(self, document_id: str) -> tuple[str, bytes] | None:
        if document_id not in await self._flagged():
            return None
        linked = {r for d in await self._domains.all() for r in d.requirement_ids}
        if document_id not in {d.id for d in await self._gateway.documents(linked)}:
            return None
        return await self._gateway.document_file(document_id)
