"""Asks the model about everything one CV has not answered yet."""

from app.modules.resume_builder.jobs import guarded
from app.modules.resume_builder.llm.base import ModelError
from app.modules.resume_builder.matching.cv_text import render
from app.modules.resume_builder.matching.database import best
from app.modules.resume_builder.matching.judge import BATCH, Judge
from app.modules.resume_builder.matching.models import CriterionAnswer, RatingState
from app.modules.resume_builder.matching.ratings import RatingService
from app.modules.resume_builder.matching.repository import RatingRepository
from app.modules.resume_builder.matching.scoring import Verdict
from app.modules.resume_builder.models import Resume
from app.modules.resume_builder.people.keys import criterion_key
from app.modules.resume_builder.people.schema import Extraction
from app.modules.resume_builder.repository import Repository
from app.modules.resume_builder.resumes.chunking import split

PART_OVERLAP = 200


class RateJob:
    def __init__(self, repository: Repository, store: RatingRepository, ratings: RatingService,
                 judge: Judge, text_limit: int) -> None:
        self._repository, self._store, self._ratings = repository, store, ratings
        self._judge, self._text_limit = judge, text_limit

    async def run(self, resume_id: str) -> None:
        resume = await self._repository.get(Resume, resume_id)
        if resume is None or not resume.is_read or await self._store.ensure_state(resume_id) is None:
            return

        async def work() -> None:
            text = render(Extraction.model_validate(resume.extracted), resume.candidate_name)
            tried: set[str] = set()
            # Looked up again each round, so that a requirement saved meanwhile is included.
            while todo := [c for c in await self._ratings.missing(resume)
                           if criterion_key(c["text"]) not in tried][:BATCH]:
                verdicts = await self._assess(todo, text)
                tried.update(criterion_key(c["text"]) for c in todo)
                rows = [CriterionAnswer(resume_id=resume_id, key=criterion_key(v.criterion), text=v.criterion,
                                        verdict=v.verdict, quote=v.quote)
                        for v in verdicts if v.verdict != "not_checked"]
                if rows and not await self._store.save_answers(resume_id, rows):
                    return  # the CV was deleted
                if not await self._repository.change(RatingState, resume_id, status="processing"):
                    return
                await self._ratings.refresh_person(resume.person_id)
            if any(criterion_key(c["text"]) in tried for c in await self._ratings.missing(resume)):
                raise ModelError("model_bad_reply")  # the model left criteria out
            await self._repository.change(RatingState, resume_id, status="ready")

        await guarded(self._repository, RatingState, resume_id, "rate", work)

    async def _assess(self, criteria: list[dict], text: str) -> list[Verdict]:
        """A long reading is judged in parts, keeping the best answer to each criterion."""
        parts = [text] if len(text) <= self._text_limit else split(text, self._text_limit, PART_OVERLAP)
        found = [await self._judge.assess(criteria, part) for part in parts]
        return [best(answers) for answers in zip(*found)]
