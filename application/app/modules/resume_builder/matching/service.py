"""Reading stored ratings for the screens."""

from dataclasses import dataclass
from hashlib import sha256

from ai_kit.jobs import is_busy
from service_kit import paging

from app.modules.resume_builder.errors import message
from app.modules.resume_builder.matching.models import Rating, RatingState
from app.modules.resume_builder.matching.ratings import PersonRating, RatingService, unanswered
from app.modules.resume_builder.matching.repository import RatingRepository
from app.modules.resume_builder.matching.scoring import Verdict
from app.modules.resume_builder.matching.suggestions import Suggestion, cvs_for, requirements_for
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
class Unfinished:
    """A chosen CV that is waiting, failed or has criteria not checked."""

    resume_id: str
    filename: str
    person_name: str
    status: str  # queued, processing, failed or ready (not fully checked)
    failure: str


@dataclass(frozen=True)
class ResultsView:
    meets: list[Candidate]
    below: list[Candidate]
    unfinished: list[Unfinished]
    pass_score: int
    version: str  # changes whenever the screen would
    polling: bool  # a CV is being rated
    meets_total: int
    below_total: int
    unfinished_total: int
    page: int
    pages: int


def _cv_results(found: PersonRating, stored: dict[str | None, Rating]) -> list[CvResult]:
    scores = [stored[cv.resume.id].score if cv.resume.id in stored else cv.score for cv in found.cvs]
    # CVs are newest first, so the first best score is the newest of the best.
    chosen = scores.index(max(scores))
    return [CvResult(cv.resume.id, cv.resume.filename, score, cv.unchecked, index == chosen, cv.verdicts)
            for index, (cv, score) in enumerate(zip(found.cvs, scores))]


@dataclass(frozen=True)
class CompareCandidate:
    person_id: str
    name: str
    score: int
    met: int
    unchecked: int
    best_cv: str  # file name


@dataclass(frozen=True)
class CompareRow:
    criterion: str
    kind: str  # must or nice
    cells: dict[str, Verdict]  # by person ID


@dataclass(frozen=True)
class Comparison:
    requirement: Requirement
    candidates: list[CompareCandidate]
    rows: list[CompareRow]
    only_this: dict[str, list[str]]  # criteria only this person meets, by person ID
    nobody: list[str]  # criteria all of them were checked on and none meets
    left_out: list[str]  # people asked for but not shown: unknown, or without a rating for the requirement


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

    async def pairs_of(self, resume_ids: list[str]) -> list[RatingState]:
        return await self._store.pairs(resume_ids=resume_ids)

    async def rating_busy(self, resume_ids: list[str]) -> bool:
        return any(is_busy(pair) for pair in await self._store.pairs(resume_ids=resume_ids))

    async def version(self, requirement_id: str) -> str:
        """A cheap fingerprint of what the results show, so a poll with nothing new can be skipped."""
        requirement = await self._requirements.get(requirement_id)
        ratings = sorted(r.id for r in await self._store.ratings(requirement_id))
        pairs = sorted((p.id, p.status, p.error_code, is_busy(p))
                       for p in await self._store.pairs(requirement_id=requirement_id))
        seen = (str(requirement.updated_at), ratings, pairs)
        return sha256(repr(seen).encode()).hexdigest()[:16]

    async def view(self, requirement_id: str, number: int = 1) -> ResultsView:
        requirement = await self._requirements.get(requirement_id)
        version = await self.version(requirement_id)  # read first, so a later change is not missed
        ranked = await self._ranked(requirement_id)
        meets_total = sum(stored[None].score >= requirement.pass_score for _, stored in ranked)
        current, pages, start = paging.window(len(ranked), number)
        candidates = await self._candidates(requirement, ranked[start:start + paging.PAGE_SIZE])
        pairs = await self._store.pairs(requirement_id=requirement_id)
        unfinished = await self._unfinished(requirement, pairs)
        return ResultsView(
            [c for c in candidates if c.score >= requirement.pass_score],
            [c for c in candidates if c.score < requirement.pass_score],
            unfinished[:paging.PAGE_SIZE], requirement.pass_score, version, any(is_busy(p) for p in pairs),
            meets_total, len(ranked) - meets_total, len(unfinished), current, pages)

    async def compare(self, requirement_id: str, person_ids: list[str]) -> Comparison:
        """People side by side on one requirement, from what is stored. Never asks the model."""
        requirement = await self._requirements.get(requirement_id)
        shown, left_out = [], []
        for person_id in dict.fromkeys(person_ids):
            person = await self._repository.get(Person, person_id)
            evaluation = await self._ratings.evaluate(requirement, person_id) if person else None
            if evaluation is None:
                left_out.append(person.name if person else person_id)
            else:
                shown.append((person, evaluation))
        candidates = [CompareCandidate(
            person.id, person.name, found.score, sum(v.verdict == "met" for v in found.verdicts), found.unchecked,
            max(found.cvs, key=lambda cv: cv.score).resume.filename) for person, found in shown]
        rows = [CompareRow(first.criterion, first.kind, {person.id: found.verdicts[index] for person, found in shown})
                for index, first in enumerate(shown[0][1].verdicts)] if shown else []
        only_this = {c.person_id: [row.criterion for row in rows if row.cells[c.person_id].verdict == "met"
                                   and all(v.verdict != "met" for pid, v in row.cells.items() if pid != c.person_id)]
                     for c in candidates}
        nobody = [row.criterion for row in rows if all(v.verdict == "not_met" for v in row.cells.values())]
        return Comparison(requirement, candidates, rows, only_this, nobody, left_out)

    async def choices(self, requirement_id: str, query: str = "") -> list[Suggestion]:
        """Analyzed CVs that could be chosen: all but those chosen and fully rated."""
        requirement = await self._requirements.get(requirement_id)
        chosen = {p.resume_id for p in await self._store.pairs(requirement_id=requirement_id)}
        resumes = [r for r in await self._repository.find(Resume, order=Resume.created_at.desc()) if r.is_read]
        answers = await self._store.answers([r.id for r in resumes])
        names = {p.id: p.name for p in await self._repository.find(Person)}
        found = cvs_for(requirement, resumes, answers, names)
        wanted = query.strip().casefold()
        return [s for s in found if not (s.value in chosen and not s.to_ask)
                and wanted in f"{s.title} {s.detail}".casefold()]

    async def choices_for_cv(self, resume_id: str, query: str = "") -> list[Suggestion]:
        """Requirements this CV could be chosen for: all but those chosen and fully rated."""
        resume = await self._repository.get(Resume, resume_id)
        if resume is None or not resume.is_read:
            return []
        chosen = {p.requirement_id for p in await self._store.pairs(resume_ids=[resume_id])}
        answers = (await self._store.answers([resume_id]))[resume_id]
        found = requirements_for(resume, await self._requirements.list(), answers)
        wanted = query.strip().casefold()
        return [s for s in found
                if not (s.value in chosen and not s.to_ask) and wanted in s.title.casefold()]

    async def _ranked(self, requirement_id: str) -> list[tuple[Person, dict[str | None, Rating]]]:
        """Everyone with a combined score, best first, with their stored scores."""
        by_person: dict[str, dict[str | None, Rating]] = {}
        for rating in await self._store.ratings(requirement_id):
            by_person.setdefault(rating.person_id, {})[rating.resume_id] = rating
        people = await self._repository.find(Person, Person.id.in_(list(by_person)))
        found = [(person, by_person[person.id]) for person in people if None in by_person[person.id]]
        return sorted(found, key=lambda item: (
            -item[1][None].score, -item[1][None].met, item[0].name.casefold()))

    async def _candidates(self, requirement: Requirement, ranked: list) -> list[Candidate]:
        found = []
        for person, stored in ranked:
            evaluation = await self._ratings.evaluate(requirement, person.id)
            if evaluation is None:
                continue
            combined = stored[None]
            found.append(Candidate(person.id, person.name, combined.score, combined.met, combined.unchecked,
                                   evaluation.verdicts, _cv_results(evaluation, stored)))
        return found

    async def _unfinished(self, requirement: Requirement, pairs: list[RatingState]) -> list[Unfinished]:
        """Chosen CVs without a complete score, failed ones first."""
        resume_ids = [pair.resume_id for pair in pairs]
        resumes = {r.id: r for r in await self._repository.find(Resume, Resume.id.in_(resume_ids))}
        answers = await self._store.answers(resume_ids)
        names = {p.id: p.name for p in await self._repository.find(
            Person, Person.id.in_([r.person_id for r in resumes.values()]))}
        found = []
        for pair in pairs:
            resume = resumes.get(pair.resume_id)
            if resume is None:
                continue
            busy, failed = is_busy(pair), pair.status == "failed"
            if pair.status == "ready" and not unanswered(resume, [requirement], answers[resume.id]):
                continue
            found.append(Unfinished(resume.id, resume.filename, names.get(resume.person_id, resume.display_name),
                                    pair.status if busy or failed else "ready",
                                    message(pair.error_code) if failed else ""))
        return sorted(found, key=lambda item: item.status != "failed")
