from typing import Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.data_management.connections.models import DatabaseConnection


class ConnectionRepository(Protocol):
    async def list(self) -> list[DatabaseConnection]: ...

    async def get(self, connection_id: str) -> DatabaseConnection | None: ...

    async def save(self, record: DatabaseConnection) -> None:
        """Insert or update. Raises IntegrityError when the name is taken."""

    async def delete(self, connection_id: str) -> None: ...


class SqlConnectionRepository:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def list(self) -> list[DatabaseConnection]:
        async with self._sessions() as session:
            query = select(DatabaseConnection).order_by(DatabaseConnection.name_key)
            return list(await session.scalars(query))

    async def get(self, connection_id: str) -> DatabaseConnection | None:
        async with self._sessions() as session:
            return await session.get(DatabaseConnection, connection_id)

    async def save(self, record: DatabaseConnection) -> None:
        async with self._sessions.begin() as session:
            await session.merge(record)

    async def delete(self, connection_id: str) -> None:
        async with self._sessions.begin() as session:
            if record := await session.get(DatabaseConnection, connection_id):
                await session.delete(record)
