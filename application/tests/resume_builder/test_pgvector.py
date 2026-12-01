"""Needs TEST_PGVECTOR_URL: a throwaway PostgreSQL with pgvector."""

import asyncio
import os

from ai_kit.vectors import SqlVectorStore
import pytest
from service_kit.db import create_engine_and_sessions

from app.modules.resume_builder.models import ResumeChunk
from tests.resume_builder.fakes import vector

URL = os.getenv("TEST_PGVECTOR_URL")
pytestmark = pytest.mark.skipif(not URL, reason="no test pgvector server")


def test_store_replaces_pieces_and_deletes_with_the_resume():
    async def scenario():
        from sqlalchemy import text

        engine, sessions = create_engine_and_sessions(URL)
        store = SqlVectorStore(sessions, ResumeChunk, "resume_id")
        async with sessions.begin() as session:
            await session.execute(text("TRUNCATE resume CASCADE"))
            for rid in ("a" * 32, "b" * 32):
                await session.execute(text(
                    "INSERT INTO resume (id, filename, sha256, size, status, error_code, candidate_name, "
                    "candidate_email, text, page_count, created_at, updated_at) VALUES "
                    "(:i, 'f', :i, 1, 'ready', '', '', '', '', 1, now(), now())"), {"i": rid})
        await store.replace("a" * 32, "m", ["python work", "sql"], [vector("python"), vector("sql")])
        await store.replace("b" * 32, "m", ["nursing"], [vector("nursing")])
        await store.replace("b" * 32, "m", ["nursing again"], [vector("nursing")])
        async def pieces():
            async with sessions() as session:
                query = text("SELECT content FROM resume_chunk ORDER BY content")
                return list(await session.scalars(query))

        stored = await pieces()
        await store.delete("b" * 32)
        after_delete = await pieces()
        async with sessions.begin() as session:
            await session.execute(text("DELETE FROM resume WHERE id = :i"), {"i": "a" * 32})
        left = await pieces()
        await engine.dispose()
        return stored, after_delete, left

    stored, after_delete, left = asyncio.run(scenario())
    assert stored == ["nursing again", "python work", "sql"]
    assert after_delete == ["python work", "sql"] and left == []
