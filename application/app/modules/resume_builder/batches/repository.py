"""Reading and changing batches. Not a subclass of the shared repository: its get and change take a batch id only."""

from service_kit.columns import now
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.resume_builder.batches.models import UNFINISHED, AnalysisBatch


class BatchRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def create(self, kind: str, resume_ids: list[str], requirement_ids: list[str]) -> AnalysisBatch:
        batch = AnalysisBatch(kind=kind, resume_ids=list(resume_ids), requirement_ids=list(requirement_ids))
        async with self._sessions.begin() as session:
            session.add(batch)
        return await self.get(batch.id)

    async def get(self, batch_id: str) -> AnalysisBatch | None:
        async with self._sessions() as session:
            return await session.get(AnalysisBatch, batch_id)

    async def change(self, batch_id: str, **values) -> bool:
        """Update a batch only if it still exists."""
        values.setdefault("updated_at", now())
        async with self._sessions.begin() as session:
            result = await session.execute(update(AnalysisBatch).where(AnalysisBatch.id == batch_id).values(**values))
        return result.rowcount > 0

    async def bump(self, batch_id: str, status: str) -> None:
        """Count one finished item (done or failed) as it happens; any outcome also shows the batch is alive."""
        values: dict = {"updated_at": now()}
        column = {"done": AnalysisBatch.done, "failed": AnalysisBatch.failed}.get(status)
        if column is not None:
            values[column.key] = column + 1
        async with self._sessions.begin() as session:
            await session.execute(update(AnalysisBatch).where(AnalysisBatch.id == batch_id).values(**values))

    async def busy_resume_ids(self, resume_ids: list[str]) -> set[str]:
        """Those of these CVs that sit in a batch which is waiting, running or paused."""
        async with self._sessions() as session:
            unfinished = await session.scalars(select(AnalysisBatch).where(AnalysisBatch.status.in_(UNFINISHED)))
            return {resume_id for batch in unfinished for resume_id in batch.resume_ids} & set(resume_ids)

    async def latest(self, kind: str) -> AnalysisBatch | None:
        async with self._sessions() as session:
            return await session.scalar(select(AnalysisBatch).where(AnalysisBatch.kind == kind)
                                        .order_by(AnalysisBatch.created_at.desc()).limit(1))
