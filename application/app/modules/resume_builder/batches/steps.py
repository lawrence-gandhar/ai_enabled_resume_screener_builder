"""What a CV's worker does, in order, and how a failure is written onto the CV."""

from ai_kit.graph.isolated import Step

from app.modules.resume_builder.matching.rate_job import RateJob
from app.modules.resume_builder.models import Resume
from app.modules.resume_builder.repository import Repository
from app.modules.resume_builder.resumes.ingest import STEPS, IngestJob


STEP_NAMES = [*STEPS, "rate"]  # in the order cv_steps runs them


def cv_steps(ingest: IngestJob, rate: RateJob) -> list[Step]:
    """Reading the CV (skipped when it is read), then rating what its chosen requirements need."""
    def step(call, *, with_batch: bool = False) -> Step:
        async def run(state: dict) -> dict:
            await (call(state["resume_id"], state["batch_id"]) if with_batch else call(state["resume_id"]))
            return {}

        return run

    # Rating gets the batch id, so it can pause between its own steps and tell what it is doing.
    return [*(step(getattr(ingest, name)) for name in STEPS), step(rate.rate, with_batch=True)]


class FailureRecorder:
    """After a CV's worker gave up: a CV not read yet is marked failed; a read one fails its pairs being rated."""

    def __init__(self, repository: Repository, rate: RateJob) -> None:
        self._repository, self._rate = repository, rate

    async def __call__(self, state: dict, code: str) -> None:
        resume = await self._repository.get(Resume, state["resume_id"])
        if resume is None:
            return
        if resume.is_read:
            await self._rate.fail(resume.id, code)
        else:
            await self._repository.change(Resume, resume.id, status="failed", error_code=code)
