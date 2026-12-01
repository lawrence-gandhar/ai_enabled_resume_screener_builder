"""Transactions over answers, ratings and rating states. A deleted owner gets nothing back."""

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.resume_builder.matching.models import CriterionAnswer, Rating, RatingState
from app.modules.resume_builder.models import Requirement, Resume
from app.modules.resume_builder.people.models import Person


class RatingRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def answers(self, resume_ids: list[str]) -> dict[str, dict[str, CriterionAnswer]]:
        """Answers by CV, then by criterion key."""
        query = select(CriterionAnswer).where(CriterionAnswer.resume_id.in_(resume_ids))
        found: dict[str, dict[str, CriterionAnswer]] = {resume_id: {} for resume_id in resume_ids}
        async with self._sessions() as session:
            for row in await session.scalars(query):
                found[row.resume_id][row.key] = row
        return found

    async def save_answers(self, resume_id: str, rows: list[CriterionAnswer]) -> bool:
        async with self._sessions.begin() as session:
            if await session.get(Resume, resume_id) is None:
                return False
            await session.execute(delete(CriterionAnswer).where(
                CriterionAnswer.resume_id == resume_id, CriterionAnswer.key.in_([row.key for row in rows])))
            session.add_all(rows)
        return True

    async def replace_ratings(self, requirement_id: str, person_id: str, rows: list[Rating]) -> None:
        async with self._sessions.begin() as session:
            await session.execute(delete(Rating).where(
                Rating.requirement_id == requirement_id, Rating.person_id == person_id))
            if (await session.get(Requirement, requirement_id) is None
                    or await session.get(Person, person_id) is None):
                return
            present = set(await session.scalars(select(Resume.id).where(Resume.person_id == person_id)))
            session.add_all(row for row in rows if row.resume_id is None or row.resume_id in present)

    async def delete_ratings(self, person_id: str) -> None:
        async with self._sessions.begin() as session:
            await session.execute(delete(Rating).where(Rating.person_id == person_id))

    async def ratings(self, requirement_id: str) -> list[Rating]:
        return await self._find(Rating.requirement_id == requirement_id)

    async def person_ratings(self, person_id: str) -> list[Rating]:
        return await self._find(Rating.person_id == person_id)

    async def _find(self, where) -> list[Rating]:
        async with self._sessions() as session:
            return list(await session.scalars(select(Rating).where(where)))

    async def ensure_state(self, resume_id: str) -> RatingState | None:
        """The CV's rating state, made if missing. None if the CV is gone."""
        async with self._sessions.begin() as session:
            if await session.get(Resume, resume_id) is None:
                return None
            state = await session.get(RatingState, resume_id)
            if state is None:
                state = RatingState(id=resume_id)
                session.add(state)
        return state

    async def states(self, resume_ids: list[str]) -> dict[str, RatingState]:
        async with self._sessions() as session:
            found = await session.scalars(select(RatingState).where(RatingState.id.in_(resume_ids)))
            return {state.id: state for state in found}
