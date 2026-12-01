"""Reading and deleting people."""

from __future__ import annotations

from dataclasses import dataclass

from service_kit.audit.service import AuditService
from service_kit.errors import AppError, ErrorCode

from app.modules.resume_builder.errors import Rejected
from app.modules.resume_builder.jobs import is_busy
from app.modules.resume_builder.models import Resume
from app.modules.resume_builder.people.models import Person
from app.modules.resume_builder.people.repository import PeopleRepository
from app.modules.resume_builder.resumes.service import ResumeService


@dataclass(frozen=True)
class Profile:
    person: Person
    items: dict[str, list]  # rows by kind, hidden ones included
    resumes: list[Resume]  # newest first


class PeopleService:
    def __init__(self, repository: PeopleRepository, resumes: ResumeService, audit: AuditService) -> None:
        self._repository, self._resumes, self._audit = repository, resumes, audit

    async def list(self) -> list[Person]:
        return await self._repository.all()

    async def skill_names(self) -> dict[str, list[str]]:
        return await self._repository.skill_names()

    async def get(self, person_id: str) -> Person:
        person = await self._repository.get(person_id)
        if person is None:
            raise AppError(ErrorCode.NOT_FOUND, "That person no longer exists", 404)
        return person

    async def profile(self, person_id: str) -> Profile:
        person = await self.get(person_id)
        return Profile(person, await self._repository.rows(person_id), await self._repository.resumes(person_id))

    async def read_cvs(self, actor: str, person_id: str) -> tuple[Person, int]:
        """Read the person's CVs that were never read. Returns how many were queued."""
        person = await self.get(person_id)
        resumes = await self._repository.resumes(person_id)
        if not resumes:
            raise Rejected("no_files")
        unread = [resume for resume in resumes if not resume.is_read]
        if not unread:
            raise Rejected("already_read")
        idle = [resume for resume in unread if not is_busy(resume)]
        if not idle:
            raise Rejected("busy")
        for resume in idle:
            await self._resumes.retry(actor, resume.id)
        return person, len(idle)

    async def delete(self, actor: str, person_id: str) -> Person:
        person = await self.get(person_id)
        for resume in await self._repository.resumes(person_id):
            await self._resumes.delete(actor, resume.id)
        await self._repository.delete(person_id)
        await self._audit.record(actor, "person.delete", person.name, "success", {"person_id": person_id})
        return person
