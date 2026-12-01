"""A requirement's test: its settings and whether participants may start it."""

from __future__ import annotations

import re

from ai_kit.errors import Rejected
from service_kit.audit.service import AuditService
from service_kit.errors import AppError, ErrorCode

from app.module import RequirementDirectory, RequirementInfo
from app.modules.interview_management.models import ExamSetup, Question
from app.modules.interview_management.repository import Repository

DEFAULT_COUNT, DEFAULT_MINUTES = 10, 30
LIMITS = {"question_count": 50, "minutes": 180, "pass_rating": 10}  # each from 1


def _parse(data: dict[str, str]) -> dict[str, int]:
    values, errors = {}, {}
    for name, most in LIMITS.items():
        text = str(data.get(name, "")).strip()
        number = int(text) if re.fullmatch(r"[0-9]{1,3}", text) else 0
        if not 1 <= number <= most:
            errors[name] = f"Enter a whole number from 1 to {most}."
        values[name] = number
    if errors:
        raise Rejected(errors=errors)
    return values


class SetupService:
    def __init__(self, repository: Repository, requirements: RequirementDirectory, audit: AuditService) -> None:
        self._repository, self._requirements, self._audit = repository, requirements, audit

    async def requirement(self, requirement_id: str) -> RequirementInfo:
        found = await self._requirements.find(requirement_id)
        if found is None:
            raise AppError(ErrorCode.NOT_FOUND, "That requirement no longer exists", 404)
        return found

    async def get(self, requirement_id: str) -> ExamSetup:
        """The saved settings, or the ones a first save would start from."""
        requirement = await self.requirement(requirement_id)
        return await self._saved(requirement_id) or ExamSetup(
            requirement_id=requirement_id, question_count=DEFAULT_COUNT, minutes=DEFAULT_MINUTES,
            pass_rating=requirement.pass_score, is_open=False)

    async def approved(self, requirement_id: str) -> int:
        return len(await self._repository.find(
            Question, Question.requirement_id == requirement_id, Question.status == "approved"))

    async def save(self, actor: str, requirement_id: str, data: dict[str, str]) -> None:
        requirement = await self.requirement(requirement_id)
        values = _parse(data)
        if saved := await self._saved(requirement_id):
            await self._repository.change(ExamSetup, saved.id, **values)
        else:
            await self._repository.add(ExamSetup(requirement_id=requirement_id, **values))
        await self._log(actor, "settings", requirement, values)

    async def open(self, actor: str, requirement_id: str) -> None:
        requirement = await self.requirement(requirement_id)
        setup = await self.get(requirement_id)
        approved = await self.approved(requirement_id)
        if approved < setup.question_count:
            raise Rejected(errors={"open": f"Approve at least {setup.question_count} questions first. "
                                           f"{approved} are approved."})
        if setup.id is None:
            setup.is_open = True
            await self._repository.add(setup)
        else:
            await self._repository.change(ExamSetup, setup.id, is_open=True)
        await self._log(actor, "open", requirement)

    async def close(self, actor: str, requirement_id: str) -> None:
        requirement = await self.requirement(requirement_id)
        saved = await self._saved(requirement_id)
        if saved and saved.is_open:
            await self._repository.change(ExamSetup, saved.id, is_open=False)
            await self._log(actor, "close", requirement)

    async def available(self, requirement_id: str) -> ExamSetup | None:
        """The settings, only if a test can be started now."""
        if await self._requirements.find(requirement_id) is None:
            return None
        saved = await self._saved(requirement_id)
        if saved and saved.is_open and await self.approved(requirement_id) >= saved.question_count:
            return saved
        return None

    async def states(self) -> dict[str, str]:
        return {row.requirement_id: "open" if row.is_open else "closed"
                for row in await self._repository.find(ExamSetup)}

    async def _saved(self, requirement_id: str) -> ExamSetup | None:
        found = await self._repository.find(ExamSetup, ExamSetup.requirement_id == requirement_id)
        return found[0] if found else None

    async def _log(self, actor: str, action: str, requirement: RequirementInfo, detail: dict | None = None) -> None:
        await self._audit.record(actor, f"test.{action}", requirement.title, "success",
                                 {"requirement_id": requirement.id} | (detail or {}))
