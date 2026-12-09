"""Attempts: starting a timed test, saving answers and marking it.

The server holds the deadline. An attempt nobody finishes is marked the next time it is looked at.
"""

from __future__ import annotations

import random
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from math import ceil

from ai_kit.errors import Rejected
from service_kit.audit.service import AuditService
from service_kit.columns import new_id, now
from service_kit.errors import AppError, ErrorCode
from sqlalchemy.exc import IntegrityError

from app.module import RequirementDirectory
from app.modules.interview_management.exams.marking import draw, score
from app.modules.interview_management.exams.setup import SetupService
from app.modules.interview_management.models import Attempt, AttemptQuestion, Participant, Question
from app.modules.interview_management.repository import Repository

GRACE_SECONDS = 10  # for the last answers to cross the network
OPTIONS = 4
# Why the proctoring page ended a test; anything else sent is ignored.
VIOLATIONS = {"tab_hidden", "window_blur", "fullscreen_exit", "camera_stopped", "screen_share_stopped"}


def utc(moment: datetime) -> datetime:
    """SQLite gives times back without their zone; they were stored as UTC."""
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


class AttemptService:
    def __init__(self, repository: Repository, requirements: RequirementDirectory, setups: SetupService,
                 audit: AuditService, clock: Callable[[], datetime] = now,
                 rng: random.Random | None = None) -> None:
        self._repository, self._requirements, self._setups = repository, requirements, setups
        self._audit, self._clock = audit, clock
        self._rng = rng or random.SystemRandom()

    async def get(self, attempt_id: str) -> Attempt:
        found = await self._repository.get(Attempt, attempt_id)
        if found is None:
            raise AppError(ErrorCode.NOT_FOUND, "That attempt no longer exists", 404)
        return await self.settle(found)

    async def everything(self) -> list[Attempt]:
        """Every attempt, newest first, with those out of time marked."""
        found = await self._repository.find(Attempt, order=Attempt.created_at.desc())
        return [await self.settle(attempt) for attempt in found]

    async def latest(self, participant_id: str, requirement_id: str) -> Attempt | None:
        found = await self._repository.find(
            Attempt, Attempt.participant_id == participant_id, Attempt.requirement_id == requirement_id,
            order=Attempt.number.desc())
        return await self.settle(found[0]) if found else None

    async def settle(self, attempt: Attempt) -> Attempt:
        """Mark an attempt whose time ran out while nobody was looking."""
        if attempt.status != "open" or self._in_time(attempt):
            return attempt
        await self._finish(attempt, {})
        return await self._repository.get(Attempt, attempt.id)

    async def start(self, participant: Participant, requirement_id: str, *, unlimited: bool = False) -> Attempt:
        """The running attempt if there is one, otherwise a new one; `unlimited` skips the admin-granted retake rule."""
        latest = await self.latest(participant.id, requirement_id)
        if latest and latest.status == "open":
            return latest
        setup = await self._setups.available(requirement_id)
        requirement = await self._requirements.find(requirement_id)
        if setup is None or requirement is None:
            raise Rejected("not_open")
        if latest and not latest.retake_allowed and not unlimited:
            raise Rejected("no_attempt")
        approved = await self._repository.find(
            Question, Question.requirement_id == requirement_id, Question.status == "approved")
        drawn = draw(approved, setup.question_count, self._rng)
        started = self._clock()
        attempt = Attempt(
            id=new_id(), participant_id=participant.id, requirement_id=requirement_id,
            requirement_title=requirement.title, number=latest.number + 1 if latest else 1, minutes=setup.minutes,
            pass_rating=setup.pass_rating, deadline=started + timedelta(minutes=setup.minutes),
            total=sum(d["marks"] for d in drawn), created_at=started)
        rows = [AttemptQuestion(attempt_id=attempt.id, position=position, **values)
                for position, values in enumerate(drawn)]
        try:
            await self._repository.add_attempt(attempt, rows)
        except IntegrityError:
            # Started at the same moment elsewhere: that attempt is the one.
            if running := await self.latest(participant.id, requirement_id):
                return running
            raise
        await self._log(participant.username, "start", attempt)
        return await self._repository.get(Attempt, attempt.id)

    async def questions(self, attempt_id: str) -> list[AttemptQuestion]:
        return await self._repository.find(
            AttemptQuestion, AttemptQuestion.attempt_id == attempt_id, order=AttemptQuestion.position)

    async def answer(self, participant_id: str, attempt_id: str, question_id: str, option: int) -> bool:
        """Save one answer, if this attempt is the participant's, running and in time."""
        attempt = await self._repository.get(Attempt, attempt_id)
        if attempt is None or attempt.participant_id != participant_id or not 0 <= option < OPTIONS:
            return False
        if (await self.settle(attempt)).status != "open":
            return False
        return await self._repository.save_answers(attempt.id, {question_id: option}, self._clock())

    async def submit(self, participant_id: str, attempt_id: str, choices: dict[str, int],
                     violation: str = "") -> Attempt:
        """Finish and mark. Choices sent with it count only if they are in time.

        `violation` says the page ended the test because the person left it; it is recorded."""
        attempt = await self._repository.get(Attempt, attempt_id)
        if attempt is None or attempt.participant_id != participant_id:
            raise AppError(ErrorCode.NOT_FOUND, "That attempt does not exist", 404)
        if attempt.status == "open":
            if violation in VIOLATIONS:
                participant = await self._repository.get(Participant, participant_id)
                await self._log(participant.username if participant else "unknown", "violation", attempt,
                                kind=violation)
            valid = {q: option for q, option in choices.items() if 0 <= option < OPTIONS}
            await self._finish(attempt, valid if self._in_time(attempt) else {})
        return await self._repository.get(Attempt, attempt.id)

    async def allow_retake(self, actor: str, attempt_id: str) -> None:
        """One more attempt, granted on the latest finished one."""
        attempt = await self.get(attempt_id)
        latest = await self.latest(attempt.participant_id, attempt.requirement_id)
        if latest.id != attempt.id or latest.status == "open":
            raise Rejected("not_latest")
        if not latest.retake_allowed:
            await self._repository.change(Attempt, latest.id, retake_allowed=True)
            await self._log(actor, "retake", latest)

    def seconds_left(self, attempt: Attempt) -> int:
        if attempt.status != "open":
            return 0
        return max(0, ceil((utc(attempt.deadline) - self._clock()).total_seconds()))

    def time_taken(self, attempt: Attempt) -> int:
        """Seconds from start to finish, never more than the limit."""
        end = utc(attempt.submitted_at) if attempt.submitted_at else self._clock()
        return min(attempt.minutes * 60, int((end - utc(attempt.created_at)).total_seconds()))

    def _in_time(self, attempt: Attempt) -> bool:
        return self._clock() <= utc(attempt.deadline) + timedelta(seconds=GRACE_SECONDS)

    async def _finish(self, attempt: Attempt, choices: dict[str, int]) -> None:
        moment, deadline = self._clock(), utc(attempt.deadline)
        status = "submitted" if moment <= deadline else "expired"
        finished = await self._repository.finish(
            attempt.id, choices, {"status": status, "submitted_at": min(moment, deadline), "updated_at": moment},
            lambda rows: score(rows, attempt.total))
        if finished:  # only the one that marked it records it
            participant = await self._repository.get(Participant, attempt.participant_id)
            await self._log(participant.username if participant else "unknown", "submit", attempt, how=status)

    async def _log(self, actor: str, action: str, attempt: Attempt, **detail) -> None:
        await self._audit.record(actor, f"test.{action}", attempt.requirement_title, "success",
                                 {"attempt_id": attempt.id} | detail)
