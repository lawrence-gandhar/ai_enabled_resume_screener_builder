"""Scores computed from stored answers and skills, and which CVs still need the model."""

from dataclasses import dataclass

from service_kit.audit.service import AuditService

from app.modules.resume_builder.jobs import JobQueue, is_busy, submit
from app.modules.resume_builder.matching.criteria import criteria_of
from app.modules.resume_builder.matching.database import combine, cv_verdicts
from app.modules.resume_builder.matching.models import Rating, RatingState
from app.modules.resume_builder.matching.repository import RatingRepository
from app.modules.resume_builder.matching.scoring import Verdict, score
from app.modules.resume_builder.models import Requirement, Resume
from app.modules.resume_builder.people.keys import criterion_key
from app.modules.resume_builder.people.repository import PeopleRepository
from app.modules.resume_builder.repository import Repository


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


def _skills(resume: Resume) -> list[str]:
    return [skill.get("name", "") for skill in (resume.extracted or {}).get("skills", [])]


def _met(verdicts: list[Verdict]) -> int:
    return sum(v.verdict == "met" for v in verdicts)


class RatingService:
    def __init__(self, repository: Repository, ratings: RatingRepository, people: PeopleRepository,
                 queue: JobQueue, audit: AuditService) -> None:
        self._repository, self._ratings, self._people = repository, ratings, people
        self._queue, self._audit = queue, audit

    async def evaluate(self, requirement: Requirement, person_id: str) -> PersonRating | None:
        """The person's verdicts as things stand. None without a CV that was read."""
        resumes = [r for r in await self._people.resumes(person_id) if r.is_read]
        if not resumes:
            return None
        answers = await self._ratings.answers([r.id for r in resumes])
        criteria = criteria_of(requirement)
        cvs = []
        for resume in resumes:
            verdicts = cv_verdicts(criteria, _skills(resume), answers[resume.id])
            unchecked = sum(v.verdict == "not_checked" for v in verdicts)
            cvs.append(CvRating(resume, verdicts, score(verdicts), unchecked))
        rows = await self._people.rows(person_id)
        profile = [row.name for row in rows["skill"] if not row.hidden]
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
        for requirement in await self._repository.find(Requirement):
            await self._store(requirement.id, person_id)

    async def refresh_requirement(self, requirement_id: str) -> None:
        for person in await self._people.all():
            await self._store(requirement_id, person.id)

    async def missing(self, resume: Resume) -> list[dict]:
        """Criteria of any requirement that neither a skill nor a saved answer settles, one per key."""
        if not resume.is_read:
            return []
        answers = (await self._ratings.answers([resume.id]))[resume.id]
        found: dict[str, dict] = {}
        for requirement in await self._repository.find(Requirement, order=Requirement.created_at.desc()):
            criteria = criteria_of(requirement)
            for criterion, verdict in zip(criteria, cv_verdicts(criteria, _skills(resume), answers)):
                if verdict.verdict == "not_checked":
                    found.setdefault(criterion_key(criterion["text"]), criterion)
        return list(found.values())

    async def enqueue(self, resume_ids: list[str]) -> int:
        """Queue a rating for each CV that has something unanswered and none waiting already."""
        states = await self._ratings.states(resume_ids)
        queued = 0
        for resume_id in resume_ids:
            resume = await self._repository.get(Resume, resume_id)
            if resume is None or not await self.missing(resume):
                continue
            waiting = states.get(resume_id)
            if waiting and waiting.status == "queued" and is_busy(waiting):
                continue
            state = await self._ratings.ensure_state(resume_id)
            if state is None:
                continue
            await self._repository.change(RatingState, resume_id, status="queued", error_code="")
            await submit(self._queue, self._repository, state, "rate")
            queued += 1
        return queued

    async def person_changed(self, person_id: str) -> None:
        await self.refresh_person(person_id)
        await self.enqueue([r.id for r in await self._people.resumes(person_id) if r.is_read])

    async def requirement_changed(self, requirement_id: str) -> None:
        """Rank at once from what is stored, then fill the gaps, best ranked people first."""
        await self.refresh_requirement(requirement_id)
        combined = [r for r in await self._ratings.ratings(requirement_id) if r.resume_id is None]
        combined.sort(key=lambda r: (-r.score, -r.met))
        resume_ids = []
        for rating in combined:
            resume_ids += [r.id for r in await self._people.resumes(rating.person_id) if r.is_read]
        await self.enqueue(resume_ids)

    async def rate_now(self, actor: str) -> int:
        # Rows can be missing although every answer is stored, as straight after the upgrade.
        for requirement in await self._repository.find(Requirement):
            await self.refresh_requirement(requirement.id)
        ready = await self._repository.find(Resume, Resume.status == "ready", order=Resume.created_at)
        queued = await self.enqueue([r.id for r in ready if r.is_read])
        await self._audit.record(actor, "match.start", "All CVs", "success", {"cvs": queued})
        return queued
