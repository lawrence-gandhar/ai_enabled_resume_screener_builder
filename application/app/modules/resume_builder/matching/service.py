"""Reading stored ratings for the screens."""

from dataclasses import dataclass
from hashlib import sha256

from app.modules.resume_builder.errors import message
from app.modules.resume_builder.jobs import is_busy
from app.modules.resume_builder.matching.models import Rating
from app.modules.resume_builder.matching.ratings import PersonRating, RatingService
from app.modules.resume_builder.matching.repository import RatingRepository
from app.modules.resume_builder.matching.scoring import Verdict
from app.modules.resume_builder.models import Requirement, Resume
from app.modules.resume_builder.people.models import Person
from app.modules.resume_builder.repository import Repository
from app.modules.resume_builder.requirements.service import RequirementService


@dataclass(frozen=True)
class CvResult:
    resume_id: str
    filename: str
    score: int
    unchecked: int
    recommended: bool
    verdicts: list[Verdict]


@dataclass(frozen=True)
class Candidate:
    person_id: str
    name: str
    score: int
    met: int
    unchecked: int
    verdicts: list[Verdict]
    cvs: list[CvResult]  # newest first


@dataclass(frozen=True)
class ResultsView:
    meets: list[Candidate]
    below: list[Candidate]
    pass_score: int
    version: str  # changes whenever the screen would
    polling: bool  # a CV is being rated
    unrated: bool  # something is unrated and nothing is running
    failure: str


def _cv_results(found: PersonRating, stored: dict[str | None, Rating]) -> list[CvResult]:
    scores = [stored[cv.resume.id].score if cv.resume.id in stored else cv.score for cv in found.cvs]
    # CVs are newest first, so the first best score is the newest of the best.
    chosen = scores.index(max(scores))
    return [CvResult(cv.resume.id, cv.resume.filename, score, cv.unchecked, index == chosen, cv.verdicts)
            for index, (cv, score) in enumerate(zip(found.cvs, scores))]


@dataclass(frozen=True)
class Fit:
    """A requirement whose pass score is reached."""

    requirement: Requirement
    score: int
    unchecked: int


@dataclass(frozen=True)
class Fits:
    rated: set[str]  # people with any rating
    found: dict[tuple[str, str | None], list[Fit]]  # by person and CV; no CV means combined

    def of(self, person_id: str, resume_id: str | None = None) -> list[Fit]:
        return self.found.get((person_id, resume_id), [])


class MatchService:
    def __init__(self, repository: Repository, store: RatingRepository, ratings: RatingService,
                 requirements: RequirementService) -> None:
        self._repository, self._store = repository, store
        self._ratings, self._requirements = ratings, requirements

    async def rate(self, actor: str) -> int:
        return await self._ratings.rate_now(actor)

    async def for_person(self, person_id: str) -> list[tuple[Requirement, list[Rating]]]:
        """The person's stored ratings, newest requirement first."""
        by_requirement: dict[str, list[Rating]] = {}
        for rating in await self._store.person_ratings(person_id):
            by_requirement.setdefault(rating.requirement_id, []).append(rating)
        requirements = await self._requirements.list()
        return [(r, by_requirement[r.id]) for r in requirements if r.id in by_requirement]

    async def fits(self) -> Fits:
        """What every person and CV fits, best score first."""
        requirements = {r.id: r for r in await self._requirements.list()}
        rated, found = set(), {}
        for rating in await self._store.all_ratings():
            requirement = requirements.get(rating.requirement_id)
            if requirement is None:
                continue
            rated.add(rating.person_id)
            if rating.score >= requirement.pass_score:
                fit = Fit(requirement, rating.score, rating.unchecked)
                found.setdefault((rating.person_id, rating.resume_id), []).append(fit)
        for fits in found.values():
            fits.sort(key=lambda f: (-f.score, f.requirement.title.casefold()))
        return Fits(rated, found)

    async def rating_busy(self, resume_ids: list[str]) -> bool:
        return any(is_busy(state) for state in (await self._store.states(resume_ids)).values())

    async def version(self, requirement_id: str) -> str:
        """A cheap fingerprint of what the results show, so a poll with nothing new can be skipped."""
        requirement = await self._requirements.get(requirement_id)
        ratings = sorted(r.id for r in await self._store.ratings(requirement_id))
        ready = [r.id for r in await self._repository.find(Resume, Resume.status == "ready")]
        states = await self._store.states(ready)
        jobs = sorted((key, s.status, s.error_code, is_busy(s)) for key, s in states.items())
        seen = (str(requirement.updated_at), sorted(ready), ratings, jobs)
        return sha256(repr(seen).encode()).hexdigest()[:16]

    async def view(self, requirement_id: str) -> ResultsView:
        requirement = await self._requirements.get(requirement_id)
        version = await self.version(requirement_id)  # read first, so a later change is not missed
        candidates = await self._candidates(requirement)
        meets = [c for c in candidates if c.score >= requirement.pass_score]
        below = [c for c in candidates if c.score < requirement.pass_score]
        polling, unrated, failure = await self._progress({c.person_id for c in candidates})
        return ResultsView(meets, below, requirement.pass_score, version, polling, unrated, failure)

    async def _candidates(self, requirement: Requirement) -> list[Candidate]:
        by_person: dict[str, dict[str | None, Rating]] = {}
        for rating in await self._store.ratings(requirement.id):
            by_person.setdefault(rating.person_id, {})[rating.resume_id] = rating
        found = []
        for person_id, stored in by_person.items():
            person = await self._repository.get(Person, person_id)
            evaluation = await self._ratings.evaluate(requirement, person_id)
            combined = stored.get(None)
            if person is None or evaluation is None or combined is None:
                continue
            found.append(Candidate(person_id, person.name, combined.score, combined.met, combined.unchecked,
                                   evaluation.verdicts, _cv_results(evaluation, stored)))
        return sorted(found, key=lambda c: (-c.score, -c.met, c.name.casefold()))

    async def _progress(self, listed: set[str]) -> tuple[bool, bool, str]:
        resumes = [r for r in await self._repository.find(Resume, Resume.status == "ready") if r.is_read]
        states = await self._store.states([r.id for r in resumes])
        if any(is_busy(state) for state in states.values()):
            return True, False, ""
        unrated = any(r.person_id not in listed for r in resumes)
        for resume in resumes:
            unrated = unrated or bool(await self._ratings.missing(resume))
        failed = next((s.error_code for s in states.values() if s.status == "failed"), "")
        return False, unrated, message(failed) if unrated and failed else ""
