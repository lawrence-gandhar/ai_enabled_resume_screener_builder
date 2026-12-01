"""The module's data access: the shared repository plus deletes that span its tables."""

from service_kit.repository import Repository as SharedRepository
from sqlalchemy import delete

from app.modules.interview_management.models import Document, DocumentChunk, DocumentRequirement


class Repository(SharedRepository):
    async def delete_document(self, document_id: str) -> None:
        async with self._sessions.begin() as session:
            for model in (DocumentRequirement, DocumentChunk):
                await session.execute(delete(model).where(model.document_id == document_id))
            await session.execute(delete(Document).where(Document.id == document_id))
