"""Transactions over a person and their detail rows."""

from service_kit.columns import now
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.resume_builder.matching.models import Rating
from app.modules.resume_builder.models import Resume
from app.modules.resume_builder.people.kinds import KINDS
from app.modules.resume_builder.people.models import Person, PersonIemsProfile, PersonSkill


class PeopleRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def get(self, person_id: str) -> Person | None:
        async with self._sessions() as session:
            return await session.get(Person, person_id)

    async def find_by_email(self, email: str) -> Person | None:
        """The person using this address now, or one it was merged into."""
        email = email.strip().lower()
        if not email:
            return None
        async with self._sessions() as session:
            found = await session.scalar(select(Person).where(Person.email == email))
            if found:
                return found
            # Few people are ever merged, so the remembered addresses are checked in code.
            people = await session.scalars(select(Person).order_by(Person.created_at))
            return next((p for p in people if email in p.other_emails), None)

    async def all(self) -> list[Person]:
        async with self._sessions() as session:
            return list(await session.scalars(select(Person).order_by(func.lower(Person.name), Person.id)))

    async def skill_names(self) -> dict[str, list[str]]:
        """Each person's visible skills."""
        query = (select(PersonSkill.person_id, PersonSkill.name).where(PersonSkill.hidden.is_(False))
                 .order_by(PersonSkill.name))
        found: dict[str, list[str]] = {}
        async with self._sessions() as session:
            for person_id, name in await session.execute(query):
                found.setdefault(person_id, []).append(name)
        return found

    async def delete(self, person_id: str) -> None:
        async with self._sessions.begin() as session:
            await session.execute(delete(Rating).where(Rating.person_id == person_id))
            await session.execute(delete(PersonIemsProfile).where(PersonIemsProfile.person_id == person_id))
            for kind in KINDS.values():
                await session.execute(delete(kind.table).where(kind.table.person_id == person_id))
            await session.execute(delete(Person).where(Person.id == person_id))

    async def create(self, person: Person) -> None:
        async with self._sessions.begin() as session:
            session.add(person)

    async def resumes(self, person_id: str) -> list[Resume]:
        """The person's CVs, newest first."""
        query = select(Resume).where(Resume.person_id == person_id).order_by(Resume.created_at.desc())
        async with self._sessions() as session:
            return list(await session.scalars(query))

    async def rows(self, person_id: str) -> dict[str, list]:
        async with self._sessions() as session:
            return {name: list(await session.scalars(
                select(kind.table).where(kind.table.person_id == person_id)
                .order_by(kind.table.created_at, kind.table.id))) for name, kind in KINDS.items()}

    async def apply_profile(self, person_id: str, fields: dict, additions: list, updates: list,
                            removals: list, iems: dict | None = None) -> bool:
        """Change a person and their rows together; nothing happens if the person is gone. `iems` is the whole
        profile IEMS sent, kept with it (one per person, replaced each time)."""
        async with self._sessions.begin() as session:
            person = await session.get(Person, person_id)
            if person is None:
                return False
            for name, value in fields.items():
                setattr(person, name, value)
            person.profile_version += 1
            person.updated_at = now()
            for row in removals:
                await session.execute(delete(type(row)).where(type(row).id == row.id))
            for row in updates:
                await session.merge(row)
            session.add_all(additions)
            if iems is not None:
                kept = await session.scalar(select(PersonIemsProfile).where(PersonIemsProfile.person_id == person_id))
                if kept is None:
                    session.add(PersonIemsProfile(person_id=person_id, data=iems, fetched_at=now()))
                else:
                    kept.data, kept.fetched_at = iems, now()
        return True

    async def iems_profile(self, person_id: str) -> PersonIemsProfile | None:
        async with self._sessions() as session:
            return await session.scalar(select(PersonIemsProfile).where(PersonIemsProfile.person_id == person_id))
