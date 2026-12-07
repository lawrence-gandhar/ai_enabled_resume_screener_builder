"""What staff have achieved: summaries, growth over time and progress per requirement."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from app.module import AttemptView, ExamGateway, RequirementDirectory


@dataclass(frozen=True)
class RequirementProgress:
    requirement_id: str
    title: str
    attempts: int
    latest: AttemptView | None
    best: AttemptView | None
    trend: list[tuple[datetime, int]]  # (submitted_at, rating_tenths), oldest first


@dataclass(frozen=True)
class Summary:
    tests_taken: int
    passed: int
    average_tenths: int | None
    best_tenths: int | None


@dataclass(frozen=True)
class Growth:
    first_tenths: int | None
    latest_tenths: int | None
    change_tenths: int | None
    monthly: list[tuple[str, int]]  # ("YYYY-MM", average tenths), oldest first


def _when(attempt: AttemptView) -> datetime:
    return attempt.submitted_at or attempt.started_at


def _average(values: list[int]) -> int:
    """Half up, like the rating of a single attempt."""
    return (sum(values) * 2 + len(values)) // (2 * len(values))


def _monthly(attempts: list[AttemptView]) -> list[tuple[str, int]]:
    months: dict[str, list[int]] = {}
    for a in sorted(attempts, key=_when):
        months.setdefault(f"{_when(a):%Y-%m}", []).append(a.rating_tenths)
    return [(month, _average(values)) for month, values in months.items()]


class ProgressService:
    def __init__(self, gateway: ExamGateway, requirements: RequirementDirectory) -> None:
        self._gateway, self._requirements = gateway, requirements

    async def _finished(self, participant_id: str) -> list[AttemptView]:
        """Finished, rated attempts, oldest first."""
        found = await self._gateway.attempts(participant_id)
        return sorted((a for a in found if a.status != "open" and a.rating_tenths is not None), key=_when)

    async def summary(self, participant_id: str) -> Summary:
        done = await self._finished(participant_id)
        ratings = [a.rating_tenths for a in done]
        return Summary(len(done), sum(1 for a in done if a.passed),
                       _average(ratings) if ratings else None, max(ratings) if ratings else None)

    async def growth(self, participant_id: str) -> Growth:
        done = await self._finished(participant_id)
        if not done:
            return Growth(None, None, None, [])
        first, latest = done[0].rating_tenths, done[-1].rating_tenths
        return Growth(first, latest, latest - first if len(done) > 1 else None, _monthly(done))

    async def organisation_monthly(self) -> list[tuple[str, int]]:
        everyone: list[AttemptView] = []
        for participant_id, _name in await self._gateway.staff_members():
            everyone.extend(await self._finished(participant_id))
        return _monthly(everyone)

    async def by_requirement(self, participant_id: str) -> list[RequirementProgress]:
        """One entry per existing requirement the person has finished a test of, newest requirement first."""
        done = await self._finished(participant_id)
        progress = []
        for requirement in await self._requirements.list():
            mine = [a for a in done if a.requirement_id == requirement.id]
            if mine:
                progress.append(RequirementProgress(
                    requirement.id, requirement.title, len(mine), mine[-1], max(mine, key=lambda a: a.rating_tenths),
                    [(_when(a), a.rating_tenths) for a in mine]))
        return progress
