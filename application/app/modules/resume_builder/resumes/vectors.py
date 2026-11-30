"""Resume text pieces and their vectors, searched by cosine distance in pgvector."""

from typing import Protocol

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.resume_builder.models import ResumeChunk


class VectorStore(Protocol):
    async def replace(self, resume_id: str, model: str, chunks: list[str], vectors: list[list[float]]) -> None: ...

    async def similarities(self, model: str, query: list[float]) -> dict[str, float]:
        """For each resume, how close its closest piece is to the query."""

    async def closest(self, resume_id: str, model: str, queries: list[list[float]], limit: int) -> list[str]:
        """The resume's pieces nearest to any query, in reading order."""

    async def delete(self, resume_id: str) -> None: ...


class SqlVectorStore:
    # Searches are exact: results are grouped per resume, which an approximate index cannot serve.
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def replace(self, resume_id, model, chunks, vectors) -> None:
        async with self._sessions.begin() as session:
            await session.execute(delete(ResumeChunk).where(ResumeChunk.resume_id == resume_id))
            session.add_all(ResumeChunk(resume_id=resume_id, position=i, content=chunk, model=model, embedding=vector)
                            for i, (chunk, vector) in enumerate(zip(chunks, vectors, strict=True)))

    async def similarities(self, model, query) -> dict[str, float]:
        distance = func.min(ResumeChunk.embedding.cosine_distance(query))
        statement = (select(ResumeChunk.resume_id, distance).where(ResumeChunk.model == model)
                     .group_by(ResumeChunk.resume_id))
        async with self._sessions() as session:
            return {resume_id: 1 - float(found) for resume_id, found in await session.execute(statement)}

    async def closest(self, resume_id, model, queries, limit) -> list[str]:
        distances = [ResumeChunk.embedding.cosine_distance(query) for query in queries]
        nearest = func.least(*distances) if len(distances) > 1 else distances[0]
        statement = (select(ResumeChunk.position, ResumeChunk.content)
                     .where(ResumeChunk.resume_id == resume_id, ResumeChunk.model == model)
                     .order_by(nearest).limit(limit))
        async with self._sessions() as session:
            rows = sorted((await session.execute(statement)).all())
        return [content for _, content in rows]

    async def delete(self, resume_id) -> None:
        async with self._sessions.begin() as session:
            await session.execute(delete(ResumeChunk).where(ResumeChunk.resume_id == resume_id))
