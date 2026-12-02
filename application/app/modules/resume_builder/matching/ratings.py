"""Chosen pairs of CV and requirement, and the scores computed for them from what is stored."""

import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from ai_kit.jobs import JobQueue, is_busy
from service_kit.audit.service import AuditService

from app.modules.resume_builder.matching.criteria import criteria_of
from app.modules.resume_builder.matching.database import combine, cv_verdicts
from app.modules.resume_builder.matching.models import Rating
from app.modules.resume_builder.matching.repository import RatingRepository
from app.modules.resume_builder.matching.scoring import Verdict, score
from app.modules.resume_builder.models import Requirement, Resume
from app.modules.resume_builder.people.keys import criterion_key
from app.modules.resume_builder.people.repository import PeopleRepository
from app.modules.resume_builder.repository import Repository

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CvRating:
    resume: Resume
    verdicts: list[Verdict]
    score: int
    unchecked: int


@dataclass(frozen=True)
class PersonRating:
    person_id: str
    cvs: list[CvRating]  # newest first
    verdicts: list[Verdict]  # combined
    score: int
    unchecked: int


def skills_of(resume: Resume) -> list[str]:
    return [skill.get("name", "") for skill in (resume.extracted or {}).get("skills", [])]


def _met(verdicts: list[Verdict]) -> int:
    return sum(v.verdict == "met" for v in verdicts)


def unanswered(resume: Resume, requirements: list[Requirement], answers: Mapping[str, object]) -> list[dict]:
    found: dict[str, dict] = {}
    for requirement in requirements:
        criteria = criteria_of(requirement)
        for criterion, verdict in zip(criteria, cv_verdicts(criteria, skills_of(resume), answers)):
            if verdict.verdict == "not_checked":
                found.setdefault(criterion_key(criterion["text"]), criterion)
    return list(found.values())


class RatingService:
    def __init__(self, repository: Repository, ratings: RatingRepository, people: PeopleRepository,
                 queue: JobQueue, audit: AuditService) -> None:
        self._repository, self._ratings, self._people = repository, ratings, people
        self._queue, self._audit = queue, audit

    async def evaluate(self, requirement: Requirement, person_id: str) -> PersonRating | None:
        """The person's verdicts as things stand, from the CVs chosen for the requirement. None without one."""
        chosen = {p.resume_id for p in await self._ratings.pairs(requirement_id=requirement.id)}
        resumes = [r for r in await self._people.resumes(person_id) if r.is_read and r.id in chosen]
        if not resumes:
            return None
        answers = await self._ratings.answers([r.id for r in resumes])
        criteria = criteria_of(requirement)
        cvs = []
        for resume in resumes:
            verdicts = cv_verdicts(criteria, skills_of(resume), answers[resume.id])
            unchecked = sum(v.verdict == "not_checked" for v in verdicts)
            cvs.append(CvRating(resume, verdicts, score(verdicts), unchecked))
        rows = await self._people.rows(person_id)
        # Skills read from a CV count only through that CV, so that an unchosen CV adds nothing.
        profile = [row.name for row in rows["skill"] if not row.hidden and row.origin == "ba"]
        verdicts, unchecked = combine(criteria, [cv.verdicts for cv in cvs], profile)
        return PersonRating(person_id, cvs, verdicts, score(verdicts), unchecked)

    async def _rows(self, requirement_id: str, person_id: str) -> list[Rating]:
        requirement = await self._repository.get(Requirement, requirement_id)
        found = await self.evaluate(requirement, person_id) if requirement else None
        if found is None:
            return []
        subjects = [(None, found), *((cv.resume.id, cv) for cv in found.cvs)]
        return [Rating(requirement_id=requirement_id, person_id=person_id, resume_id=resume_id,
                       score=item.score, met=_met(item.verdicts), unchecked=item.unchecked)
                for resume_id, item in subjects]

    async def _store(self, requirement_id: str, person_id: str) -> None:
        await self._ratings.replace_ratings(
            requirement_id, person_id, lambda: self._rows(requirement_id, person_id))

    async def refresh_person(self, person_id: str) -> None:
        """Recompute every requirement the person has chosen CVs or scores for, after a profile change."""
        resume_ids = [r.id for r in await self._people.resumes(person_id)]
        chosen = [p.requirement_id for p in await self._ratings.pairs(resume_ids=resume_ids)]
        scored = [r.requirement_id for r in await self._ratings.person_ratings(person_id)]
        await self.refresh(person_id, [*chosen, *scored])

    async def refresh(self, person_id: str, requirement_ids: list[str]) -> None:
        for requirement_id in dict.fromkeys(requirement_ids):
            await self._store(requirement_id, person_id)

    async def refresh_answered(self, person_id: str, keys: set[str], asked_for: list[str]) -> None:
        """After new answers: the requirements asked for, and other chosen ones sharing an answered criterion."""
        resume_ids = [r.id for r in await self._people.resumes(person_id)]
        chosen = [p.requirement_id for p in await self._ratings.pairs(resume_ids=resume_ids)]
        others = await self._repository.find(Requirement, Requirement.id.in_(set(chosen) - set(asked_for)))
        sharing = [r.id for r in others if keys & {criterion_key(c["text"]) for c in criteria_of(r)}]
        await self.refresh(person_id, [*asked_for, *sharing])

    async def refresh_requirement(self, requirement_id: str) -> None:
        resume_ids = [p.resume_id for p in await self._ratings.pairs(requirement_id=requirement_id)]
        chosen = [r.person_id for r in await self._repository.find(Resume, Resume.id.in_(resume_ids))]
        scored = [r.person_id for r in await self._ratings.ratings(requirement_id)]
        for person_id in dict.fromkeys([*chosen, *scored]):
            await self._store(requirement_id, person_id)

    async def missing(self, resume: Resume, requirements: list[Requirement]) -> list[dict]:
        """Criteria that neither a skill nor a saved answer settles, one per key."""
        if not resume.is_read:
            return []
        return unanswered(resume, requirements, (await self._ratings.answers([resume.id]))[resume.id])

    async def choose(self, actor: str, wanted: list[tuple[str, str]],
                     start: Callable[[dict[str, list[str]]], Awaitable[int]] | None = None) -> tuple[int, int]:
        """Choose (requirement, CV) pairs and start what needs the model. Returns pairs and CVs started.

        `start` is given the pairs to rate by CV and returns how many CVs it started; by default each CV is
        queued as its own rating job."""
        by_cv: dict[str, list[Requirement]] = {}
        for requirement_id, resume_id in dict.fromkeys(wanted):
            requirement = await self._repository.get(Requirement, requirement_id)
            resume = await self._repository.get(Resume, resume_id)
            if requirement is not None and resume is not None and resume.is_read:
                by_cv.setdefault(resume_id, []).append(requirement)
        accepted = 0
        to_start: dict[str, list[str]] = {}
        changed: dict[str, list[str]] = {}  # requirements to recompute, by person
        for resume_id, requirements in by_cv.items():
            resume = await self._repository.get(Resume, resume_id)
            before = await self._ratings.pairs(resume_ids=[resume_id])
            # A pair still waiting means a job is already in the queue for this CV.
            waiting = any(p.status == "queued" and is_busy(p) for p in before)
            new = []
            for requirement in requirements:
                pair = await self._ratings.select(requirement.id, resume_id)
                if pair is None:
                    continue
                accepted += 1
                changed.setdefault(resume.person_id, []).append(requirement.id)
                if is_busy(pair):
                    continue
                needs_model = bool(await self.missing(resume, [requirement]))
                await self._ratings.mark([pair.id], "queued" if needs_model else "ready")
                if needs_model:
                    new.append(pair.id)
            if new and not waiting:
                to_start[resume_id] = new
        queued = await (start or self._queue_each)(to_start)
        for person_id, requirement_ids in changed.items():
            await self.refresh(person_id, requirement_ids)
        await self._audit.record(actor, "match.start", "Chosen CVs", "success", {"pairs": accepted, "cvs": queued})
        return accepted, queued

    async def _queue_each(self, to_start: dict[str, list[str]]) -> int:
        return sum([await self._submit(resume_id, pair_ids) for resume_id, pair_ids in to_start.items()])

    async def _submit(self, resume_id: str, pair_ids: list[str]) -> int:
        try:
            await self._queue.enqueue("rate", resume_id)
        except Exception as error:
            logger.error("Job could not be queued", extra={"context": {"kind": "rate", "type": type(error).__name__}})
            await self._ratings.mark(pair_ids, "failed", "queue_unavailable")
            return 0
        return 1

    async def remove(self, actor: str, requirement_id: str, resume_id: str) -> None:
        """Take a CV out of a requirement. Its saved answers stay."""
        resume = await self._repository.get(Resume, resume_id)
        if resume is None:
            return
        await self._ratings.unselect(requirement_id, resume_id)
        await self.refresh(resume.person_id, [requirement_id])
        await self._audit.record(actor, "match.remove", resume.filename, "success",
                                 {"requirement_id": requirement_id, "resume_id": resume_id})
