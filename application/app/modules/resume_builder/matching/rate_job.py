"""Asks the model what the requirements chosen for one CV still need to know."""

from collections.abc import Awaitable, Callable

from ai_kit.graph.failures import failure_code
from ai_kit.graph.outcome import Skip
from ai_kit.llm.base import ModelError

from app.modules.resume_builder.matching.judge import Judge
from app.modules.resume_builder.matching.models import RatingState
from app.modules.resume_builder.matching.rating_graph import RatingGraph, Report
from app.modules.resume_builder.matching.ratings import RatingService
from app.modules.resume_builder.matching.repository import RatingRepository
from app.modules.resume_builder.models import Requirement, Resume
from app.modules.resume_builder.repository import Repository

PENDING = ("queued", "processing")
IsPaused = Callable[[str], Awaitable[bool]]


async def _never_paused(batch_id: str) -> bool:
    return False


async def _no_report(batch_id: str, resume_id: str, detail: str) -> None:
    return None


class RateJob:
    def __init__(self, repository: Repository, store: RatingRepository, ratings: RatingService,
                 judge: Judge, text_limit: Callable[[], int], is_paused: IsPaused | None = None,
                 report: Report | None = None) -> None:
        self._repository, self._store, self._ratings = repository, store, ratings
        self._judge, self._text_limit = judge, text_limit
        self._graph = RatingGraph(repository, store, ratings, judge, text_limit, self._pending,
                                  is_paused or _never_paused, report or _no_report)

    async def rate(self, resume_id: str, batch_id: str = "") -> None:
        """Rate what the CV's chosen requirements still need. Raises on failure; Skip if the CV is gone.

        With a batch id the rating can be paused between its steps and tells what it is doing."""
        if await self._graph.run(resume_id, batch_id):
            # The pairs are already marked failed; raising makes the batch count this CV as failed, not done.
            raise ModelError("model_bad_reply")

    async def fail(self, resume_id: str, code: str) -> None:
        """Record a failed rating on the pairs that were being worked on."""
        resume = await self._repository.get(Resume, resume_id)
        if resume is not None:
            await self._fail(resume, code)

    async def run(self, resume_id: str) -> None:
        try:
            await self.rate(resume_id)
        except Skip:
            return
        except Exception as error:
            await self.fail(resume_id, failure_code(error, "rate"))

    async def _pending(self, resume_id: str) -> list[tuple[RatingState, Requirement]]:
        found = []
        for pair in await self._store.pairs(resume_ids=[resume_id]):
            if pair.status in PENDING:
                requirement = await self._repository.get(Requirement, pair.requirement_id)
                if requirement is not None:
                    found.append((pair, requirement))
        return found

    async def _fail(self, resume: Resume, code: str) -> None:
        """Pairs being worked on fail, unless they already have every answer."""
        for pair, requirement in await self._pending(resume.id):
            if pair.status != "processing":
                continue  # chosen meanwhile; its own job will take it
            if await self._ratings.missing(resume, [requirement]):
                await self._store.mark([pair.id], "failed", code)
            else:
                await self._store.mark([pair.id], "ready")
