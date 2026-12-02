"""Pieces of a document's text and their vectors, kept in pgvector."""

from collections.abc import Collection
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker


@dataclass(frozen=True)
class Piece:
    owner_id: str
    content: str


class VectorStore(Protocol):
    async def replace(self, owner_id: str, model: str, chunks: list[str], vectors: list[list[float]]) -> None: ...

    async def delete(self, owner_id: str) -> None: ...

    async def search(self, owner_ids: Collection[str], model: str, vector: list[float], limit: int) -> list[Piece]:
        """The nearest pieces made by `model` among these owners', nearest first."""


class SqlVectorStore:
    """`table` has position, content, model and embedding columns, and `owner` naming whose pieces they are."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession], table: type, owner: str) -> None:
        self._sessions, self._table, self._owner = sessions, table, owner

    def _of(self, owner_id: str):
        return delete(self._table).where(getattr(self._table, self._owner) == owner_id)

    async def replace(self, owner_id, model, chunks, vectors) -> None:
        async with self._sessions.begin() as session:
            await session.execute(self._of(owner_id))
            session.add_all(
                self._table(**{self._owner: owner_id}, position=i, content=chunk, model=model, embedding=vector)
                for i, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True)))

    async def delete(self, owner_id) -> None:
        async with self._sessions.begin() as session:
            await session.execute(self._of(owner_id))

    async def search(self, owner_ids, model, vector, limit) -> list[Piece]:
        if not owner_ids:
            return []
        owner = getattr(self._table, self._owner)
        query = (select(owner, self._table.content)
                 .where(owner.in_(list(owner_ids)), self._table.model == model)
                 .order_by(self._table.embedding.cosine_distance(vector), owner, self._table.position)
                 .limit(limit))
        async with self._sessions() as session:
            return [Piece(owner_id, content) for owner_id, content in await session.execute(query)]
