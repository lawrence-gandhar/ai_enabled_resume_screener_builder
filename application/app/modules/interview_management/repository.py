"""The module's data access: the shared repository plus deletes that span its tables."""

from service_kit.repository import Repository as SharedRepository
from sqlalchemy import delete, update

from app.modules.interview_management.models import (
    Assignment,
    Document,
    DocumentChunk,
    DocumentRequirement,
    Participant,
    Question,
)


class Repository(SharedRepository):
    async def delete_document(self, document_id: str) -> None:
        async with self._sessions.begin() as session:
            for model in (DocumentRequirement, DocumentChunk):
                await session.execute(delete(model).where(model.document_id == document_id))
            from_it = Question.document_id == document_id
            await session.execute(delete(Question).where(from_it, Question.status != "approved"))
            # Approved questions outlive their source, which they then no longer point to.
            await session.execute(update(Question).where(from_it).values(document_id=None))
            await session.execute(delete(Document).where(Document.id == document_id))

    async def delete_participant(self, participant_id: str) -> None:
        async with self._sessions.begin() as session:
            await session.execute(delete(Assignment).where(Assignment.participant_id == participant_id))
            await session.execute(delete(Participant).where(Participant.id == participant_id))

    async def change_assignments(self, requirement_id: str, added: set[str], removed: set[str]) -> None:
        """Participant IDs added to and removed from a requirement, changed together."""
        async with self._sessions.begin() as session:
            await session.execute(delete(Assignment).where(
                Assignment.requirement_id == requirement_id, Assignment.participant_id.in_(removed)))
            session.add_all(Assignment(participant_id=p, requirement_id=requirement_id) for p in added)

    async def change_links(self, added: set[tuple[str, str]], removed: set[tuple[str, str]]) -> None:
        """Pairs of document ID and requirement ID, changed together."""
        async with self._sessions.begin() as session:
            for document_id, requirement_id in removed:
                await session.execute(delete(DocumentRequirement).where(
                    DocumentRequirement.document_id == document_id,
                    DocumentRequirement.requirement_id == requirement_id))
            session.add_all(DocumentRequirement(document_id=d, requirement_id=r) for d, r in added)
