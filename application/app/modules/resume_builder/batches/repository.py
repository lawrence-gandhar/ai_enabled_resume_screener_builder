"""Reading and changing batches. Not a subclass of the shared repository: its get and change take a batch id only."""

from service_kit.columns import now
from sqlalchemy import case, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.resume_builder.batches.models import UNFINISHED, AnalysisBatch, BatchItem


class BatchRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def create(self, kind: str, resume_ids: list[str], requirement_ids: list[str]) -> AnalysisBatch:
        batch = AnalysisBatch(kind=kind, resume_ids=list(resume_ids), requirement_ids=list(requirement_ids))
        async with self._sessions.begin() as session:
            session.add(batch)
            await session.flush()
            session.add_all(BatchItem(batch_id=batch.id, resume_id=resume_id) for resume_id in dict.fromkeys(resume_ids))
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

    async def items(self, batch_id: str, limit: int) -> list[BatchItem]:
        """The CVs worth a look first: those at work, then the failed, then the waiting, then the finished."""
        order = case((BatchItem.state.in_(("running", "retrying", "paused")), 0), (BatchItem.state == "failed", 1),
                     (BatchItem.state == "waiting", 2), else_=3)
        async with self._sessions() as session:
            return list(await session.scalars(select(BatchItem).where(BatchItem.batch_id == batch_id)
                                              .order_by(order, BatchItem.started_at, BatchItem.id).limit(limit)))

    async def activity(self, batch_id: str, resume_id: str, step: str, event: str, attempt: int = 1) -> None:
        """Show what a CV's worker is doing: a step starting, a temporary failure being retried, or a pause."""
        values: dict = {"updated_at": now()}
        if event == "start":
            values.update(step=step, state="running", attempt=1, detail="", started_at=now())
        elif event == "retry":
            values.update(step=step, state="retrying", attempt=attempt)
        elif event == "paused":
            values.update(step=step, state="paused")
        await self._change_item(batch_id, resume_id, values)

    async def detail(self, batch_id: str, resume_id: str, text: str) -> None:
        """Say what the step of a CV is doing inside, until its next step starts."""
        await self._change_item(batch_id, resume_id, {"detail": text, "updated_at": now()})

    async def finish_item(self, batch_id: str, resume_id: str, status: str, code: str = "") -> None:
        await self._change_item(batch_id, resume_id, {"state": status, "error_code": code, "detail": "", "updated_at": now()})

    async def reset_failed_items(self, batch_id: str) -> None:
        """A retry gives every failed CV a fresh turn."""
        async with self._sessions.begin() as session:
            await session.execute(update(BatchItem).where(BatchItem.batch_id == batch_id, BatchItem.state == "failed")
                                  .values(state="waiting", step="", error_code="", detail="", attempt=1, started_at=None,
                                          updated_at=now()))

    async def _change_item(self, batch_id: str, resume_id: str, values: dict) -> None:
        async with self._sessions.begin() as session:
            await session.execute(update(BatchItem).where(BatchItem.batch_id == batch_id,
                                                          BatchItem.resume_id == resume_id).values(**values))
