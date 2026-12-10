"""Reading and deleting people."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from ai_kit.files import FileStore
from service_kit.audit.service import AuditService
from service_kit.errors import AppError, ErrorCode

from app.modules.resume_builder.models import Resume
from app.modules.resume_builder.people.iems import (CONFIDENTIAL, SOURCE, IemsClient, IemsError, kept_copy, photo_type,
                                                    read)
from app.modules.resume_builder.people.kinds import KINDS
from app.modules.resume_builder.people.models import Person
from app.modules.resume_builder.people.repository import PeopleRepository
from app.modules.resume_builder.resumes.service import ResumeService


@dataclass(frozen=True)
class Fetched:
    rows: int  # rows added from IEMS
    photo: str  # saved, failed (could not be downloaded) or none (IEMS has no photo for this person)


@dataclass(frozen=True)
class Profile:
    person: Person
    items: dict[str, list]  # rows by kind, hidden ones included
    resumes: list[Resume]  # newest first


class PeopleService:
    def __init__(self, repository: PeopleRepository, resumes: ResumeService, audit: AuditService,
                 iems: IemsClient | None = None, on_change: Callable[[str], Awaitable[None]] | None = None,
                 photos: FileStore | None = None) -> None:
        self._repository, self._resumes, self._audit = repository, resumes, audit
        self._iems, self._on_change, self._photos = iems, on_change, photos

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

    async def fetch_profile(self, actor: str, person_id: str) -> Fetched:
        """Fill the profile from IEMS, by the person's email. The rows from an earlier fetch are replaced; rows from
        CVs and from the BA team stay, and an item a CV already has is not added twice. The photo is downloaded too and
        replaces the last one; if IEMS has none, the old one goes."""
        person = await self.get(person_id)
        if not person.email:
            raise IemsError("iems_no_email")
        if self._iems is None:
            raise IemsError("iems_not_configured")
        data = await self._iems.profile(person.email)
        found = read(data)
        existing = await self._repository.rows(person_id)
        ours = [row for rows in existing.values() for row in rows if row.added_by.startswith(SOURCE)]
        taken = {(name, row.key) for name, rows in existing.items() for row in rows if row not in ours}
        additions = []
        for name, items in found.items.items():
            kind = KINDS[name]
            for item in items:
                values = kind.fit(item)
                key = kind.key(values)
                if not key or (name, key) in taken:
                    continue
                taken.add((name, key))
                added_by = CONFIDENTIAL if name == "experience" and values["employer"] in found.confidential_employers else SOURCE
                additions.append(kind.table(person_id=person_id, resume_id=None, origin="ba", added_by=added_by,
                                            key=key, **values))
        # A CV rebuild must not undo what IEMS says about the person: those fields are kept as corrected by hand.
        fields = found.fields | {"locked": sorted({*person.locked, *found.fields})}
        await self._repository.apply_profile(person_id, fields, additions, [], ours, kept_copy(data))
        photo = await self._fetch_photo(person_id, found.photo_url)
        await self._audit.record(actor, "person.fetch", person.name, "success",
                                 {"person_id": person_id, "rows": len(additions), "photo": photo})
        if self._on_change:
            await self._on_change(person_id)
        return Fetched(len(additions), photo)

    async def _fetch_photo(self, person_id: str, url: str) -> str:
        if self._photos is None or self._iems is None:
            return "none"
        if not url:
            self._photos.delete(person_id)  # IEMS has no photo for them (any more)
            return "none"
        try:
            self._photos.save(person_id, await self._iems.photo(url))
        except IemsError:
            return "failed"  # the profile is still filled; the photo from an earlier fetch stays
        return "saved"

    async def iems_profile(self, person_id: str):
        """What IEMS last sent about this person, whole, with the time it was fetched; None if never fetched."""
        return await self._repository.iems_profile(person_id)

    def photo(self, person_id: str) -> tuple[bytes, str] | None:
        """The person's picture and its type, if one was fetched."""
        if self._photos is None or not self._photos.path(person_id).exists():
            return None
        data = self._photos.read(person_id)
        return (data, photo_type(data)) if photo_type(data) else None

    def photo_version(self, person_id: str) -> str:
        """Changes whenever the picture does, so a browser does not keep showing the old one."""
        path = self._photos.path(person_id) if self._photos else None
        return str(int(path.stat().st_mtime)) if path and path.exists() else ""

    async def delete(self, actor: str, person_id: str) -> Person:
        person = await self.get(person_id)
        for resume in await self._repository.resumes(person_id):
            await self._resumes.delete(actor, resume.id)
        await self._repository.delete(person_id)
        if self._photos:
            self._photos.delete(person_id)
        await self._audit.record(actor, "person.delete", person.name, "success", {"person_id": person_id})
        return person
