"""Which documents a requirement's questions may be written from."""

from ai_kit.llm.base import Embedder

from app.modules.interview_management.models import Document, DocumentRequirement
from app.modules.interview_management.repository import Repository


class Sources:
    def __init__(self, repository: Repository, embedder: Embedder) -> None:
        self._repository, self._embedder = repository, embedder

    async def usable(self, requirement_id: str) -> list[Document]:
        """Linked, ready and vectorized with the current embedding model."""
        links = await self._repository.find(
            DocumentRequirement, DocumentRequirement.requirement_id == requirement_id)
        return await self._repository.find(
            Document, Document.id.in_([link.document_id for link in links]), Document.status == "ready",
            Document.vector_model == self._embedder.model)
