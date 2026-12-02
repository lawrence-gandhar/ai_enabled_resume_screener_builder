"""Asks the model what the requirements chosen for one CV still need to know."""

from collections.abc import Callable

from ai_kit.chunking import split
from ai_kit.graph.failures import failure_code
from ai_kit.graph.outcome import Skip
from ai_kit.llm.base import ModelError

from app.modules.resume_builder.matching.cv_text import render
from app.modules.resume_builder.matching.database import best
from app.modules.resume_builder.matching.judge import BATCH, Judge
from app.modules.resume_builder.matching.models import CriterionAnswer, RatingState
from app.modules.resume_builder.matching.ratings import RatingService
from app.modules.resume_builder.matching.repository import RatingRepository
from app.modules.resume_builder.matching.scoring import Verdict
from app.modules.resume_builder.models import Requirement, Resume
from app.modules.resume_builder.people.keys import criterion_key
from app.modules.resume_builder.people.schema import Extraction
from app.modules.resume_builder.repository import Repository

PART_OVERLAP = 200
PENDING = ("queued", "processing")


class RateJob:
    def __init__(self, repository: Repository, store: RatingRepository, ratings: RatingService,
                 judge: Judge, text_limit: Callable[[], int]) -> None:
        self._repository, self._store, self._ratings = repository, store, ratings
        self._judge, self._text_limit = judge, text_limit

    async def rate(self, resume_id: str) -> None:
        """Rate what the CV's chosen requirements still need. Raises on failure; Skip if the CV is gone."""
        resume = await self._repository.get(Resume, resume_id)
        if resume is None:
            raise Skip
        if resume.is_read and await self._pending(resume_id) and await self._work(resume):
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

    async def _work(self, resume: Resume) -> bool:
        """Rate the pending pairs. True when the model left criteria out and some pair failed for it."""
        text = render(Extraction.model_validate(resume.extracted), resume.candidate_name)
        tried: set[str] = set()
        seen: list[tuple[RatingState, Requirement]] = []
        # Looked up again each round, so that a pair chosen meanwhile is included.
        while pending := await self._pending(resume.id):
            seen = pending
            await self._store.mark([pair.id for pair, _ in seen], "processing")
            missing = await self._ratings.missing(resume, [requirement for _, requirement in seen])
            todo = [c for c in missing if criterion_key(c["text"]) not in tried][:BATCH]
            if not todo:
                break
            verdicts = await self._assess(todo, text)
            tried.update(criterion_key(c["text"]) for c in todo)
            rows = [CriterionAnswer(resume_id=resume.id, key=criterion_key(v.criterion), text=v.criterion,
                                    verdict=v.verdict, quote=v.quote)
                    for v in verdicts if v.verdict != "not_checked"]
            if rows and not await self._store.save_answers(resume.id, rows):
                return False  # the CV was deleted
            await self._ratings.refresh_answered(
                resume.person_id, {criterion_key(row.text) for row in rows},
                [requirement.id for _, requirement in seen])
        failed = False
        for pair, requirement in seen:
            left = await self._ratings.missing(resume, [requirement])
            if any(criterion_key(c["text"]) in tried for c in left):
                await self._store.mark([pair.id], "failed", "model_bad_reply")  # the model left criteria out
                failed = True
            else:
                await self._store.mark([pair.id], "ready")
        return failed

    async def _fail(self, resume: Resume, code: str) -> None:
        """Pairs being worked on fail, unless they already have every answer."""
        for pair, requirement in await self._pending(resume.id):
            if pair.status != "processing":
                continue  # chosen meanwhile; its own job will take it
            if await self._ratings.missing(resume, [requirement]):
                await self._store.mark([pair.id], "failed", code)
            else:
                await self._store.mark([pair.id], "ready")

    async def _assess(self, criteria: list[dict], text: str) -> list[Verdict]:
        """A long reading is judged in parts, keeping the best answer to each criterion."""
        limit = self._text_limit()  # asked for on each rating, so a reloaded context size reaches the next job
        parts = [text] if len(text) <= limit else split(text, limit, PART_OVERLAP)
        found = [await self._judge.assess(criteria, part) for part in parts]
        return [best(answers) for answers in zip(*found)]
