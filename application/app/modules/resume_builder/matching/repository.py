"""Transactions over answers, ratings and chosen pairs. A deleted owner gets nothing back."""

from collections.abc import Awaitable, Callable

from sqlalchemy import delete, select, true, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.resume_builder.columns import now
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

    async def replace_ratings(self, requirement_id: str, person_id: str,
                              compute: Callable[[], Awaitable[list[Rating]]]) -> None:
        """Computes under a lock on the person, so an older result never lands after a newer one."""
        async with self._sessions.begin() as session:
            lock = select(Person.id).where(Person.id == person_id).with_for_update(key_share=True)
            present = await session.scalar(lock) and await session.get(Requirement, requirement_id)
            rows = await compute() if present else []
            await session.execute(delete(Rating).where(
                Rating.requirement_id == requirement_id, Rating.person_id == person_id))
            if rows:
                cvs = set(await session.scalars(select(Resume.id).where(Resume.person_id == person_id)))
                session.add_all(row for row in rows if row.resume_id is None or row.resume_id in cvs)

    async def delete_ratings(self, person_id: str) -> None:
        async with self._sessions.begin() as session:
            await session.execute(delete(Rating).where(Rating.person_id == person_id))

    async def ratings(self, requirement_id: str) -> list[Rating]:
        return await self._find(Rating.requirement_id == requirement_id)

    async def person_ratings(self, person_id: str) -> list[Rating]:
        return await self._find(Rating.person_id == person_id)

    async def all_ratings(self) -> list[Rating]:
        return await self._find(true())

    async def _find(self, where) -> list[Rating]:
        async with self._sessions() as session:
            return list(await session.scalars(select(Rating).where(where)))

    async def select(self, requirement_id: str, resume_id: str) -> RatingState | None:
        """The chosen pair, made if missing. None if the requirement or CV is gone."""
        async with self._sessions.begin() as session:
            if (await session.get(Requirement, requirement_id) is None
                    or await session.get(Resume, resume_id) is None):
                return None
            pair = await session.scalar(select(RatingState).where(
                RatingState.requirement_id == requirement_id, RatingState.resume_id == resume_id))
            if pair is None:
                pair = RatingState(requirement_id=requirement_id, resume_id=resume_id)
                session.add(pair)
        return pair

    async def pairs(self, *, requirement_id: str | None = None,
                    resume_ids: list[str] | None = None) -> list[RatingState]:
        query = select(RatingState).order_by(RatingState.created_at, RatingState.id)
        if requirement_id is not None:
            query = query.where(RatingState.requirement_id == requirement_id)
        if resume_ids is not None:
            query = query.where(RatingState.resume_id.in_(resume_ids))
        async with self._sessions() as session:
            return list(await session.scalars(query))

    async def mark(self, pair_ids: list[str], status: str, error_code: str = "") -> None:
        """Only pairs that still exist change."""
        async with self._sessions.begin() as session:
            await session.execute(update(RatingState).where(RatingState.id.in_(pair_ids))
                                  .values(status=status, error_code=error_code, updated_at=now()))

    async def unselect(self, requirement_id: str, resume_id: str) -> None:
        async with self._sessions.begin() as session:
            await session.execute(delete(RatingState).where(
                RatingState.requirement_id == requirement_id, RatingState.resume_id == resume_id))
