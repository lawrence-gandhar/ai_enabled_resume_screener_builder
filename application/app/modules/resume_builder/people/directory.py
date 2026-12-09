"""What other modules may do with people: put someone on the People list."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.resume_builder.people.models import Person


class PersonDirectory:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def ensure(self, name: str, email: str) -> None:
        """Add the person, without a CV. An address already on the list is left as it is, so a CV uploaded later
        with the same email joins this person."""
        email = email.strip().lower()
        email = email if "@" in email else ""  # a username that is not an address has nothing to match a CV by
        async with self._sessions.begin() as session:
            if email and await session.scalar(select(Person.id).where(Person.email == email)):
                return
            session.add(Person(name=name.strip(), email=email or None))
