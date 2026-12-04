"""Domains: every requirement, and the subjects the Admin groups tests under."""

from __future__ import annotations

from dataclasses import dataclass

from ai_kit.errors import Rejected
from service_kit.audit.service import AuditService
from service_kit.errors import AppError, ErrorCode
from sqlalchemy.exc import IntegrityError

from app.module import RequirementDirectory
from app.modules.staff_learning.models import StaffDomain, StaffDomainTest
from app.modules.staff_learning.repository import Repository

REQUIREMENT, SUBJECT = "requirement", "subject"
TAKEN = "A domain with this name already exists."


@dataclass(frozen=True)
class Domain:
    key: str  # "req:<requirement id>" or "sub:<id>"
    name: str
    description: str
    kind: str
    requirement_ids: tuple[str, ...]


def _fixed() -> AppError:
    return AppError(ErrorCode.REQUEST_REJECTED, "A requirement's domain cannot be changed or deleted.", 400)


def _missing() -> AppError:
    return AppError(ErrorCode.NOT_FOUND, "That domain no longer exists", 404)


class DomainService:
    def __init__(self, repository: Repository, requirements: RequirementDirectory, audit: AuditService) -> None:
        self._repository, self._requirements, self._audit = repository, requirements, audit

    async def all(self) -> list[Domain]:
        """Every requirement first, then the subjects by name."""
        listed = await self._requirements.list()
        known = {r.id for r in listed}
        members = await self._members()
        subjects = sorted(await self._repository.find(StaffDomain), key=lambda d: (d.name.casefold(), d.id))
        return [Domain(f"req:{r.id}", r.title, "", REQUIREMENT, (r.id,)) for r in listed] + [
            self._subject(row, [r for r in members.get(row.id, []) if r in known]) for row in subjects]

    async def find(self, key: str) -> Domain | None:
        kind, _, ident = key.partition(":")
        if kind == "req":
            found = await self._requirements.find(ident)
            return Domain(key, found.title, "", REQUIREMENT, (found.id,)) if found else None
        if kind != "sub":
            return None
        row = await self._repository.get(StaffDomain, ident)
        return await self._load(row) if row else None

    async def create(self, actor: str, data: dict[str, str]) -> Domain:
        name, description = await self._details(data)
        row = StaffDomain(name=name, description=description)
        try:
            await self._repository.add(row)
        except IntegrityError:
            raise Rejected(errors={"name": TAKEN}) from None
        await self._log(actor, "create", row)
        return self._subject(row, [])

    async def rename(self, actor: str, key: str, data: dict[str, str]) -> Domain:
        row = await self._subject_row(key)
        name, description = await self._details(data, row.id)
        try:
            await self._repository.change(StaffDomain, row.id, name=name, description=description)
        except IntegrityError:
            raise Rejected(errors={"name": TAKEN}) from None
        await self._log(actor, "update", row)
        return await self._load(await self._repository.get(StaffDomain, row.id))

    async def delete(self, actor: str, key: str) -> None:
        row = await self._subject_row(key)
        await self._repository.delete_domain(row.id)
        await self._log(actor, "delete", row)

    async def set_tests(self, actor: str, key: str, requirement_ids: list[str]) -> None:
        row = await self._subject_row(key)
        chosen = list(dict.fromkeys(requirement_ids))
        known = {r.id for r in await self._requirements.list()}
        if any(r not in known for r in chosen):
            raise Rejected(errors={"tests": "Choose from the requirements that exist."})
        await self._repository.replace_tests(row.id, chosen)
        await self._log(actor, "tests", row)

    async def _subject_row(self, key: str) -> StaffDomain:
        kind, _, ident = key.partition(":")
        if kind == "req":
            raise _fixed()
        row = await self._repository.get(StaffDomain, ident) if kind == "sub" else None
        if row is None:
            raise _missing()
        return row

    async def _details(self, data: dict[str, str], own_id: str | None = None) -> tuple[str, str]:
        name = str(data.get("name", "")).strip()
        if not name:
            raise Rejected(errors={"name": "Enter the name."})
        taken = [d for d in await self._repository.find(StaffDomain) if d.id != own_id]
        if any(d.name.casefold() == name.casefold() for d in taken):
            raise Rejected(errors={"name": TAKEN})
        return name, str(data.get("description", "")).strip()

    async def _members(self) -> dict[str, list[str]]:
        found: dict[str, list[str]] = {}
        for link in await self._repository.find(StaffDomainTest, order=StaffDomainTest.requirement_id):
            found.setdefault(link.domain_id, []).append(link.requirement_id)
        return found

    async def _load(self, row: StaffDomain) -> Domain:
        known = {r.id for r in await self._requirements.list()}
        links = await self._repository.find(
            StaffDomainTest, StaffDomainTest.domain_id == row.id, order=StaffDomainTest.requirement_id)
        return self._subject(row, [link.requirement_id for link in links if link.requirement_id in known])

    @staticmethod
    def _subject(row: StaffDomain, requirement_ids: list[str]) -> Domain:
        return Domain(f"sub:{row.id}", row.name, row.description, SUBJECT, tuple(requirement_ids))

    async def _log(self, actor: str, action: str, row: StaffDomain) -> None:
        await self._audit.record(actor, f"domain.{action}", row.name, "success", {"domain_id": row.id})
