from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.audit.models import AuditEvent


class AuditRepository(Protocol):
    async def add(self, event: AuditEvent) -> None: ...


class SqlAuditRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def add(self, event: AuditEvent) -> None:
        async with self._sessions.begin() as session:
            session.add(event)
