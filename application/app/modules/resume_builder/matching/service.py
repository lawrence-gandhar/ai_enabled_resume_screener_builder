"""Starting match runs, running them, and reading their results."""

from dataclasses import asdict, dataclass

from service_kit.audit.service import AuditService

from app.modules.resume_builder.settings import ResumeBuilderSettings as Settings
from app.modules.resume_builder.errors import Rejected
from app.modules.resume_builder.jobs import JobQueue, guarded, is_busy, submit
from app.modules.resume_builder.llm.base import Embedder, ModelError
from app.modules.resume_builder.matching.judge import Judge
from app.modules.resume_builder.matching.redaction import redact
from app.modules.resume_builder.matching.scoring import Verdict, score
from app.modules.resume_builder.models import MatchResult, MatchRun, Requirement, Resume
from app.modules.resume_builder.repository import Repository
from app.modules.resume_builder.requirements.service import RequirementService
from app.modules.resume_builder.resumes.vectors import VectorStore

TOP = 3
EXCERPTS = 12


def criteria_of(requirement: Requirement) -> list[dict]:
    found = [{"kind": "must", "text": text} for text in requirement.must_have]
    if requirement.min_years:
        found.append({"kind": "must", "text": f"At least {requirement.min_years} years of relevant experience"})
    return found + [{"kind": "nice", "text": text} for text in requirement.nice_to_have]


@dataclass(frozen=True)
class Candidate:
    resume_id: str
    name: str
    score: int | None
    similarity: float
    verdicts: list[Verdict]
    error_code: str = ""
    person_id: str | None = None


@dataclass(frozen=True)
class RunView:
    id: str
    status: str
    error_code: str
    done: int
    total: int
    created_at: object
    top: list[Candidate]
    ranked: list[Candidate]
    not_assessed: list[Candidate]


class MatchService:
    def __init__(self, repository: Repository, requirements: RequirementService, embedder: Embedder,
                 vectors: VectorStore, judge: Judge, queue: JobQueue, audit: AuditService,
                 settings: Settings) -> None:
        self._repository, self._requirements, self._embedder = repository, requirements, embedder
        self._vectors, self._judge, self._queue = vectors, judge, queue
        self._audit, self._settings = audit, settings

    async def start(self, actor: str, requirement_id: str) -> MatchRun:
        requirement = await self._requirements.get(requirement_id)
        current = await self._latest_row(requirement_id)
        if current and is_busy(current):
            return current
        if not await self._repository.find(Resume, Resume.status == "ready"):
            raise Rejected("no_resumes")
        run = MatchRun(requirement_id=requirement_id, status="queued", criteria=criteria_of(requirement))
        await self._repository.add(run)
        await self._audit.record(actor, "match.start", requirement.title, "success", {"run_id": run.id})
        await submit(self._queue, self._repository, run, "match")
        return run

    async def run(self, run_id: str) -> None:
        """The background job. Running it again starts the run afresh."""
        run = await self._repository.get(MatchRun, run_id)
        if run is None:
            return

        async def work() -> None:
            await self._repository.remove(MatchResult, MatchResult.run_id == run_id)
            criteria = run.criteria
            queries = await self._embedder.embed_queries([c["text"] for c in criteria])
            ready = {r.id: r for r in await self._repository.find(Resume, Resume.status == "ready")}
            closeness = dict.fromkeys(ready, 0.0)
            for query in queries:
                for resume_id, value in (await self._vectors.similarities(self._embedder.model, query)).items():
                    if resume_id in closeness:
                        closeness[resume_id] += value / len(queries)
            order = sorted(ready, key=lambda rid: (-closeness[rid], ready[rid].display_name))
            shortlist, rest = order[:self._settings.shortlist_size], order[self._settings.shortlist_size:]
            for resume_id in rest:
                await self._repository.add(MatchResult(run_id=run_id, resume_id=resume_id, similarity=closeness[resume_id]))
            await self._repository.change(MatchRun, run_id, total=len(shortlist), done=0)

            failures = []
            for done, resume_id in enumerate(shortlist, 1):
                resume = ready[resume_id]
                result = MatchResult(run_id=run_id, resume_id=resume_id, similarity=closeness[resume_id], assessed=True)
                try:
                    verdicts = await self._judge.assess(criteria, await self._text_for(resume, queries))
                    result.score, result.verdicts = score(verdicts), [asdict(v) for v in verdicts]
                except ModelError as error:
                    if error.code != "model_bad_reply":
                        raise  # the server itself is the problem
                    result.error_code = error.code
                    failures.append(error.code)
                if await self._repository.get(Resume, resume_id) is not None:
                    await self._repository.add(result)
                if not await self._repository.change(MatchRun, run_id, done=done):
                    return  # the requirement was deleted
            if shortlist and len(failures) == len(shortlist):
                raise ModelError(failures[0])
            await self._repository.change(MatchRun, run_id, status="ready")

        await guarded(self._repository, MatchRun, run_id, "match", work)

    async def _text_for(self, resume: Resume, queries) -> str:
        text = resume.text
        if len(text) > self._settings.text_limit:
            # Too long for the model: give it the pieces the vector search finds most relevant.
            pieces = await self._vectors.closest(resume.id, self._embedder.model, queries, EXCERPTS)
            text = "\n\n".join(pieces)[:self._settings.text_limit]
        return redact(text, resume.candidate_name)

    async def _latest_row(self, requirement_id: str) -> MatchRun | None:
        runs = await self._repository.find(
            MatchRun, MatchRun.requirement_id == requirement_id, order=MatchRun.created_at.desc())
        return runs[0] if runs else None

    async def latest(self, requirement_id: str) -> RunView | None:
        run = await self._latest_row(requirement_id)
        if run is None:
            return None
        ranked, not_assessed = [], []
        if run.status == "ready":
            resumes = {r.id: r for r in await self._repository.find(Resume)}
            for row in await self._repository.find(MatchResult, MatchResult.run_id == run.id):
                resume = resumes.get(row.resume_id)
                candidate = Candidate(row.resume_id, resume.display_name if resume else "Deleted", row.score,
                                      row.similarity, [Verdict(**v) for v in row.verdicts], row.error_code,
                                      resume.person_id if resume else None)
                (ranked if row.assessed else not_assessed).append(candidate)
            ranked.sort(key=lambda c: (c.score is None, -(c.score or 0), -c.similarity, c.name))
            not_assessed.sort(key=lambda c: -c.similarity)
        top = [c for c in ranked if c.score is not None][:TOP]
        return RunView(run.id, run.status, run.error_code, run.done, run.total, run.created_at, top, ranked, not_assessed)
