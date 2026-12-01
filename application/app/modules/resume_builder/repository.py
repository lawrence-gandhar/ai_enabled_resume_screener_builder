"""Data access. One generic repository; module-specific queries live with their callers' needs."""

from typing import TypeVar

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.resume_builder.matching.models import CriterionAnswer, Rating, RatingState
from app.modules.resume_builder.models import MatchResult, MatchRun, Requirement, Resume, ResumeChunk, TailoredCV, now
from app.modules.resume_builder.people.kinds import KINDS

Row = TypeVar("Row")


class Repository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def get(self, model: type[Row], row_id: str) -> Row | None:
        async with self._sessions() as session:
            return await session.get(model, row_id)

    async def find(self, model: type[Row], *where, order=None) -> list[Row]:
        query = select(model).where(*where)
        if order is not None:
            query = query.order_by(order)
        async with self._sessions() as session:
            return list(await session.scalars(query))

    async def add(self, *rows) -> None:
        async with self._sessions.begin() as session:
            session.add_all(rows)

    async def change(self, model: type[Row], row_id: str, **values) -> bool:
        """Update a row only if it still exists, so a late job cannot bring one back."""
        if hasattr(model, "updated_at"):
            values.setdefault("updated_at", now())
        async with self._sessions.begin() as session:
            result = await session.execute(update(model).where(model.id == row_id).values(**values))
        return result.rowcount > 0

    async def remove(self, model, *where) -> None:
        async with self._sessions.begin() as session:
            await session.execute(delete(model).where(*where))

    async def delete_resume(self, resume_id: str) -> None:
        async with self._sessions.begin() as session:
            for model in (MatchResult, TailoredCV, ResumeChunk, CriterionAnswer, Rating):
                await session.execute(delete(model).where(model.resume_id == resume_id))
            await session.execute(delete(RatingState).where(RatingState.id == resume_id))
            for kind in KINDS.values():
                await session.execute(
                    update(kind.table).where(kind.table.resume_id == resume_id).values(resume_id=None))
            await session.execute(delete(Resume).where(Resume.id == resume_id))

    async def delete_requirement(self, requirement_id: str) -> None:
        runs = select(MatchRun.id).where(MatchRun.requirement_id == requirement_id)
        async with self._sessions.begin() as session:
            await session.execute(delete(MatchResult).where(MatchResult.run_id.in_(runs)))
            for model in (MatchRun, TailoredCV, Rating):
                await session.execute(delete(model).where(model.requirement_id == requirement_id))
            await session.execute(delete(Requirement).where(Requirement.id == requirement_id))
