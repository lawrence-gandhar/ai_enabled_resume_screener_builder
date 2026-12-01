"""Which person a CV belongs to."""

from app.modules.resume_builder.models import Resume
from app.modules.resume_builder.people.models import EMAIL_LENGTH, Person
from app.modules.resume_builder.people.repository import PeopleRepository
from app.modules.resume_builder.people.schema import Extraction


class PersonResolver:
    def __init__(self, repository: PeopleRepository) -> None:
        self._repository = repository

    async def resolve(self, resume: Resume, found: Extraction) -> str:
        """The CV's current person, else the one with its email, else a new one."""
        if resume.person_id and await self._repository.get(resume.person_id):
            return resume.person_id
        existing = await self._repository.find_by_email(found.email)
        if existing:
            return existing.id
        email = found.email.strip().lower()[:EMAIL_LENGTH]
        person = Person(name=found.name.strip() or resume.filename, email=email or None)
        await self._repository.create(person)
        return person.id
