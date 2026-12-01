"""Resume text pieces and their vectors, kept in pgvector."""

from typing import Protocol

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.resume_builder.models import ResumeChunk


class VectorStore(Protocol):
    async def replace(self, resume_id: str, model: str, chunks: list[str], vectors: list[list[float]]) -> None: ...

    async def delete(self, resume_id: str) -> None: ...


class SqlVectorStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def replace(self, resume_id, model, chunks, vectors) -> None:
        async with self._sessions.begin() as session:
            await session.execute(delete(ResumeChunk).where(ResumeChunk.resume_id == resume_id))
            session.add_all(ResumeChunk(resume_id=resume_id, position=i, content=chunk, model=model, embedding=vector)
                            for i, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True)))

    async def delete(self, resume_id) -> None:
        async with self._sessions.begin() as session:
            await session.execute(delete(ResumeChunk).where(ResumeChunk.resume_id == resume_id))
