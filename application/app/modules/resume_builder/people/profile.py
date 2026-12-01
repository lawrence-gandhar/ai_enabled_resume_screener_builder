"""Rebuilds a profile from all of a person's CVs, leaving the BA team's rows alone."""

from collections.abc import Awaitable, Callable

from app.modules.resume_builder.models import Resume
from app.modules.resume_builder.people.kinds import KINDS, items_of
from app.modules.resume_builder.people.models import Person
from app.modules.resume_builder.people.repository import PeopleRepository
from app.modules.resume_builder.people.schema import Extraction

TEXT_FIELDS = ("name", "phone", "location", "headline", "summary")


def _newest(found: list[Extraction], field: str):
    return next((value for item in found if (value := getattr(item, field))), None)


class ProfileBuilder:
    def __init__(self, repository: PeopleRepository,
                 on_change: Callable[[str], Awaitable[None]] | None = None) -> None:
        self._repository, self._on_change = repository, on_change

    async def rebuild(self, person_id: str) -> None:
        person = await self._repository.get(person_id)
        if person is None:
            return
        resumes = await self._repository.resumes(person_id)
        found = [Extraction.model_validate(r.extracted) for r in resumes if r.extracted]
        existing = await self._repository.rows(person_id)
        additions, updates, removals = [], [], []
        for name, kind in KINDS.items():
            wanted: dict[str, tuple[dict, str]] = {}  # key to values and source CV, newest first
            for resume in (r for r in resumes if r.extracted):
                for item in items_of(Extraction.model_validate(resume.extracted))[name]:
                    values = kind.fit(item)
                    wanted.setdefault(kind.key(values), (values, resume.id))
            for row in existing[name]:
                if row.origin == "ba" or row.hidden:
                    wanted.pop(row.key, None)
                    wanted.pop(row.replaces, None)
            for row in existing[name]:
                if row.origin == "ba" or row.hidden:
                    continue
                if row.key not in wanted:
                    removals.append(row)
                    continue
                values, resume_id = wanted.pop(row.key)
                changes = values | {"resume_id": resume_id}
                if any(getattr(row, field) != value for field, value in changes.items()):
                    for field, value in changes.items():
                        setattr(row, field, value)
                    updates.append(row)
            additions += [kind.table(person_id=person_id, resume_id=resume_id, origin="cv", key=key, **values)
                          for key, (values, resume_id) in wanted.items()]
        fields = await self._details(person, resumes, found)
        if await self._repository.apply_profile(person_id, fields, additions, updates, removals):
            if self._on_change:
                await self._on_change(person_id)

    async def _details(self, person: Person, resumes: list[Resume], found: list[Extraction]) -> dict:
        """The newest CV wins, except for fields corrected by hand."""
        fields = {name: (_newest(found, name) or "")[:getattr(Person, name).type.length]
                  for name in TEXT_FIELDS}
        fields["links"] = _newest(found, "links") or []
        fields["name"] = fields["name"] or person.name
        fields["email"] = await self._email(person, resumes, found)
        return {name: value for name, value in fields.items() if name not in person.locked}

    async def _email(self, person: Person, resumes: list[Resume], found: list[Extraction]) -> str | None:
        read = [item.email.strip().lower()[:200] for item in found if item.email.strip()]
        # An address remembered from a merge never replaces the main one.
        for email in (e for e in read if e not in person.other_emails):
            if email == person.email:
                return email
            owner = await self._repository.find_by_email(email)
            if owner is None or owner.id == person.id:
                return email
        # Nothing newer: keep the address unless every CV that could support it has gone.
        supported = not resumes or any(r.candidate_email.strip().lower() == person.email for r in resumes)
        return person.email if supported or person.email in read else None
