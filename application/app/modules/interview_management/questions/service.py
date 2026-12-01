"""Reviewing questions: only approved ones will be used in tests."""

from __future__ import annotations

import hashlib
import re
import unicodedata

from ai_kit.errors import Rejected
from ai_kit.quotes import normalise
from service_kit.audit.service import AuditService
from service_kit.errors import AppError, ErrorCode

from app.module import RequirementDirectory, RequirementInfo
from app.modules.interview_management.models import Question
from app.modules.interview_management.repository import Repository

STATUSES = ("draft", "approved", "rejected")
OPTIONS = 4
MAX_MARKS = 100
REPEATED = "Another question says the same."


def question_key(text: str) -> str:
    """The same question whatever its case, spacing and punctuation. Hashed, so any length fits an index."""
    folded = unicodedata.normalize("NFKC", text).casefold()
    return hashlib.sha256("".join(c for c in folded if c.isalnum() or c in "+#").encode()).hexdigest()


def distinct(options: list[str]) -> bool:
    return len({normalise(option) for option in options}) == len(options)


def parse_edit(data: dict[str, str]) -> dict:
    errors: dict[str, str] = {}
    text = str(data.get("text", "")).strip()
    if not text:
        errors["text"] = "Enter the question."
    options = [str(data.get(f"option_{n}", "")).strip() for n in range(OPTIONS)]
    seen: set[str] = set()
    for number, option in enumerate(options):
        if not option:
            errors[f"option_{number}"] = "Enter this option."
        elif normalise(option) in seen:
            errors[f"option_{number}"] = "This repeats an earlier option."
        seen.add(normalise(option))
    correct = str(data.get("correct", ""))
    if correct not in {str(n) for n in range(OPTIONS)}:
        errors["correct"] = "Choose the correct option."
    marks_text = str(data.get("marks", "")).strip()
    marks = int(marks_text) if re.fullmatch(r"[0-9]{1,3}", marks_text) else 0
    if not 1 <= marks <= MAX_MARKS:
        errors["marks"] = f"Enter a whole number from 1 to {MAX_MARKS}."
    if errors:
        raise Rejected(errors=errors)
    return {"text": text, "options": options, "correct": int(correct), "marks": marks}


class QuestionService:
    def __init__(self, repository: Repository, requirements: RequirementDirectory, audit: AuditService) -> None:
        self._repository, self._requirements, self._audit = repository, requirements, audit

    async def requirement(self, requirement_id: str) -> RequirementInfo:
        found = await self._requirements.find(requirement_id)
        if found is None:
            raise AppError(ErrorCode.NOT_FOUND, "That requirement no longer exists", 404)
        return found

    async def list(self, requirement_id: str, status: str) -> list[Question]:
        return await self._repository.find(
            Question, Question.requirement_id == requirement_id, Question.status == status,
            order=Question.created_at)

    async def counts(self, requirement_id: str) -> dict[str, int]:
        found = await self._repository.find(Question, Question.requirement_id == requirement_id)
        return {status: sum(q.status == status for q in found) for status in STATUSES}

    async def approved_counts(self) -> dict[str, int]:
        """Approved questions per requirement."""
        counts: dict[str, int] = {}
        for question in await self._repository.find(Question, Question.status == "approved"):
            counts[question.requirement_id] = counts.get(question.requirement_id, 0) + 1
        return counts

    async def get(self, requirement_id: str, question_id: str) -> Question:
        question = await self._repository.get(Question, question_id)
        if question is None or question.requirement_id != requirement_id:
            raise AppError(ErrorCode.NOT_FOUND, "That question no longer exists", 404)
        return question

    async def approve(self, actor: str, requirement_id: str, question_id: str) -> None:
        await self._set_status(actor, requirement_id, question_id, "approved", "approve")

    async def reject(self, actor: str, requirement_id: str, question_id: str) -> None:
        await self._set_status(actor, requirement_id, question_id, "rejected", "reject")

    async def edit(self, actor: str, requirement_id: str, question_id: str, data: dict[str, str]) -> None:
        question = await self.get(requirement_id, question_id)
        values = parse_edit(data)
        key = question_key(values["text"])
        if await self._repository.find(Question, Question.requirement_id == requirement_id, Question.key == key,
                                       Question.id != question_id):
            raise Rejected(errors={"text": REPEATED})
        await self._repository.change(Question, question_id, key=key, **values)
        await self._log(actor, "edit", question)

    async def _set_status(self, actor: str, requirement_id: str, question_id: str, status: str,
                          action: str) -> None:
        question = await self.get(requirement_id, question_id)
        if question.status == status:
            return
        await self._repository.change(Question, question_id, status=status)
        await self._log(actor, action, question)

    async def _log(self, actor: str, action: str, question: Question) -> None:
        await self._audit.record(actor, f"question.{action}", question.text, "success",
                                 {"question_id": question.id, "requirement_id": question.requirement_id})
