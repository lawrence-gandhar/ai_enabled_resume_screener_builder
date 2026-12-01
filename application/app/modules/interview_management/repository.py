"""The module's data access: the shared repository plus deletes that span its tables."""

from collections.abc import Callable
from datetime import datetime

from service_kit.repository import Repository as SharedRepository
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.interview_management.models import (
    Assignment,
    Attempt,
    AttemptQuestion,
    Document,
    DocumentChunk,
    DocumentRequirement,
    Participant,
    Question,
)


async def _lock(session: AsyncSession, attempt_id: str, **values) -> bool:
    """Change a running attempt and hold it until the transaction ends.

    Saving answers and marking both start here, so an answer cannot land after the marks are counted.
    """
    result = await session.execute(
        update(Attempt).where(Attempt.id == attempt_id, Attempt.status == "open").values(**values))
    return result.rowcount > 0


async def _choose(session: AsyncSession, attempt_id: str, choices: dict[str, int]) -> int:
    """Set the answers of this attempt's own questions; the number that were."""
    changed = 0
    for question_id, option in choices.items():
        result = await session.execute(update(AttemptQuestion).where(
            AttemptQuestion.id == question_id, AttemptQuestion.attempt_id == attempt_id).values(chosen=option))
        changed += result.rowcount
    return changed


class Repository(SharedRepository):
    async def add_attempt(self, attempt: Attempt, questions: list[AttemptQuestion]) -> None:
        async with self._sessions.begin() as session:
            session.add(attempt)
            await session.flush()  # the questions refer to it
            session.add_all(questions)

    async def save_answers(self, attempt_id: str, choices: dict[str, int], moment: datetime) -> bool:
        """False when the attempt is finished or a question is not one of its own."""
        async with self._sessions.begin() as session:
            if not await _lock(session, attempt_id, updated_at=moment):
                return False
            return await _choose(session, attempt_id, choices) == len(choices)

    async def finish(self, attempt_id: str, choices: dict[str, int], values: dict,
                     score: Callable[[list[AttemptQuestion]], dict]) -> bool:
        """Mark a running attempt, once. False when it was already finished."""
        async with self._sessions.begin() as session:
            if not await _lock(session, attempt_id, **values):
                return False
            await _choose(session, attempt_id, choices)
            rows = list(await session.scalars(
                select(AttemptQuestion).where(AttemptQuestion.attempt_id == attempt_id)))
            await session.execute(update(Attempt).where(Attempt.id == attempt_id).values(**score(rows)))
        return True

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
            attempts = select(Attempt.id).where(Attempt.participant_id == participant_id)
            await session.execute(delete(AttemptQuestion).where(AttemptQuestion.attempt_id.in_(attempts)))
            await session.execute(delete(Attempt).where(Attempt.participant_id == participant_id))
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
