"""Starting analyses and ratings as batches, and what a person can do to a batch."""

import logging
from datetime import UTC, datetime

from ai_kit.graph.runner import FINISHED, BatchRunner
from ai_kit.jobs import JobQueue
from service_kit.audit.service import AuditService

from app.modules.resume_builder.batches.models import AnalysisBatch, BatchItem
from app.modules.resume_builder.batches.repository import BatchRepository
from app.modules.resume_builder.matching.ratings import RatingService
from app.modules.resume_builder.matching.repository import RatingRepository
from app.modules.resume_builder.models import Resume
from app.modules.resume_builder.repository import Repository
from app.modules.resume_builder.resumes.service import ResumeService

logger = logging.getLogger(__name__)
START, RETRY = "batch", "batch_retry"  # the two job kinds
ACTIVITY_SHOWN = 8  # CVs listed under a batch's progress; the rest are only counted


class BatchService:
    def __init__(self, batches: BatchRepository, runner: BatchRunner, queue: JobQueue, audit: AuditService,
                 repository: Repository, rating_store: RatingRepository, resumes: ResumeService,
                 ratings: RatingService) -> None:
        self._batches, self._runner, self._queue, self._audit = batches, runner, queue, audit
        self._repository, self._rating_store = repository, rating_store
        self._resumes, self._ratings = resumes, ratings

    async def get(self, batch_id: str) -> AnalysisBatch | None:
        return await self._batches.get(batch_id)

    async def current(self, kind: str) -> AnalysisBatch | None:
        """The newest batch of this kind, for the screen that shows progress."""
        return await self._batches.latest(kind)

    async def activity(self, batch_id: str, limit: int = ACTIVITY_SHOWN) -> list[tuple[BatchItem, str]]:
        """What the CVs most worth watching are doing, with the name to show for each."""
        shown = []
        for item in await self._batches.items(batch_id, limit):
            resume = await self._repository.get(Resume, item.resume_id)
            if resume is not None:  # a deleted CV has nothing left to watch
                shown.append((item, resume.display_name))
        return shown

    async def start_analyze(self, actor: str, resume_ids: list[str]) -> int:
        """One batch for the CVs that were never read and are not waiting. Returns how many."""
        busy = await self._batches.busy_resume_ids(list(resume_ids))
        return await self._resumes.analyze(actor, [i for i in resume_ids if i not in busy], start=self._start_analyze)

    async def start_rate(self, actor: str, wanted: list[tuple[str, str]]) -> tuple[int, int]:
        """Choose the pairs, then one batch for the CVs whose pairs need the model. Returns pairs and CVs."""
        return await self._ratings.choose(actor, wanted, start=self._start_rate)

    async def pause(self, actor: str, batch_id: str) -> None:
        batch = await self._batches.get(batch_id)
        if batch is not None:
            await self._runner.pause(batch_id)
            await self._record(actor, "batch.pause", batch)

    async def resume(self, actor: str, batch_id: str) -> None:
        """Queue the batch to go on: from where it was paused, or where a lost worker left it."""
        batch = await self._batches.get(batch_id)
        if batch is not None and self._runner.can_resume(batch):
            await self._batches.change(batch_id, paused=False)
            await self._enqueue(START, batch_id)
            await self._record(actor, "batch.resume", batch)

    async def retry_failed(self, actor: str, batch_id: str) -> None:
        batch = await self._batches.get(batch_id)
        if batch is not None and batch.status in FINISHED and batch.failed:
            if batch.kind == "rate":  # a failed pair is not waiting for the model until it is queued again
                failed = [p.id for p in await self._rating_store.pairs(resume_ids=batch.resume_ids)
                          if p.status == "failed"]
                await self._rating_store.mark(failed, "queued")
            # Leaving the finished status first means a second click cannot queue a second retry.
            await self._batches.change(batch_id, status="pending", finished_at=None)
            await self._batches.reset_failed_items(batch_id)
            if not await self._enqueue(RETRY, batch_id):
                await self._batches.change(batch_id, status=batch.status, finished_at=batch.finished_at)
                return
            await self._record(actor, "batch.retry", batch)

    async def run(self, batch_id: str) -> None:
        """The job: start a waiting or paused batch (it stops again if still paused), or recover a lost one."""
        batch = await self._batches.get(batch_id)
        if batch is None:
            return
        if batch.status in ("pending", "paused"):
            await self._runner.start(batch_id)
        else:
            await self._runner.resume(batch_id)

    async def run_retry(self, batch_id: str) -> None:
        await self._runner.retry_failed(batch_id)

    async def _start_analyze(self, resumes: list[Resume]) -> None:
        if not resumes:
            return
        batch = await self._batches.create("analyze", [r.id for r in resumes], [])
        if not await self._enqueue(START, batch.id):
            await self._batches.change(batch.id, status="failed", finished_at=datetime.now(UTC))
            for resume in resumes:
                await self._repository.change(Resume, resume.id, status="failed", error_code="queue_unavailable")

    async def _start_rate(self, to_start: dict[str, list[str]]) -> int:
        if not to_start:
            return 0
        batch = await self._batches.create("rate", list(to_start), [])
        if await self._enqueue(START, batch.id):
            return len(to_start)
        await self._batches.change(batch.id, status="failed", finished_at=datetime.now(UTC))
        for pair_ids in to_start.values():
            await self._rating_store.mark(pair_ids, "failed", "queue_unavailable")
        return 0

    async def _enqueue(self, kind: str, batch_id: str) -> bool:
        try:
            await self._queue.enqueue(kind, batch_id)
        except Exception as error:
            logger.error("Job could not be queued", extra={"context": {"kind": kind, "type": type(error).__name__}})
            return False
        return True

    async def _record(self, actor: str, action: str, batch: AnalysisBatch) -> None:
        await self._audit.record(actor, action, f"{batch.kind} batch", "success", {"batch_id": batch.id})
