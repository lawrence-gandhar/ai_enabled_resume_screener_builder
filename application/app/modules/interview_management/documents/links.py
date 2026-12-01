"""Which documents serve which requirements: any number of each."""

from service_kit.audit.service import AuditService
from service_kit.errors import AppError, ErrorCode

from app.module import RequirementDirectory, RequirementInfo
from app.modules.interview_management.models import Document, DocumentRequirement
from app.modules.interview_management.repository import Repository

Pair = tuple[str, str]  # document ID, requirement ID


class LinkService:
    def __init__(self, repository: Repository, requirements: RequirementDirectory, audit: AuditService) -> None:
        self._repository, self._requirements, self._audit = repository, requirements, audit

    async def requirements(self) -> list[RequirementInfo]:
        return await self._requirements.list()

    async def requirement(self, requirement_id: str) -> RequirementInfo:
        found = await self._requirements.find(requirement_id)
        if found is None:
            raise AppError(ErrorCode.NOT_FOUND, "That requirement no longer exists", 404)
        return found

    async def by_document(self) -> dict[str, list[RequirementInfo]]:
        """Each linked document's requirements, in the directory's order. Deleted ones are left out."""
        linked = await self.by_requirement()
        found: dict[str, list[RequirementInfo]] = {}
        for requirement in await self._requirements.list():
            for document_id in linked.get(requirement.id, ()):
                found.setdefault(document_id, []).append(requirement)
        return found

    async def by_requirement(self) -> dict[str, set[str]]:
        """Each requirement's document IDs. Deleted requirements are left out."""
        existing = {r.id for r in await self._requirements.list()}
        found: dict[str, set[str]] = {}
        for link in await self._repository.find(DocumentRequirement):
            if link.requirement_id in existing:
                found.setdefault(link.requirement_id, set()).add(link.document_id)
        return found

    async def set_for_document(self, actor: str, document_id: str, shown: list[str], chosen: list[str]) -> None:
        """Link the chosen requirements and unlink the other shown ones. Those not shown stay as they are."""
        document = await self._repository.get(Document, document_id)
        if document is None:
            raise AppError(ErrorCode.NOT_FOUND, "That document no longer exists", 404)
        scope = {r.id for r in await self._requirements.list()} & set(shown)
        await self._save(actor, document.filename, {(document_id, r) for r in scope},
                         {(document_id, r) for r in scope & set(chosen)})

    async def set_for_requirement(self, actor: str, requirement_id: str, shown: list[str],
                                  chosen: list[str]) -> None:
        requirement = await self.requirement(requirement_id)
        scope = {d.id for d in await self._repository.find(Document)} & set(shown)
        await self._save(actor, requirement.title, {(d, requirement_id) for d in scope},
                         {(d, requirement_id) for d in scope & set(chosen)})

    async def _save(self, actor: str, target: str, scope: set[Pair], wanted: set[Pair]) -> None:
        current = {(link.document_id, link.requirement_id)
                   for link in await self._repository.find(DocumentRequirement)} & scope
        added, removed = wanted - current, current - wanted
        if not added and not removed:
            return
        await self._repository.change_links(added, removed)
        await self._audit.record(actor, "document.link", target, "success",
                                 {"linked": len(added), "unlinked": len(removed)})
