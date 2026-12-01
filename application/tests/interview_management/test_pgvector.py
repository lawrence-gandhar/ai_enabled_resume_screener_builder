"""Needs TEST_PGVECTOR_URL: a throwaway PostgreSQL with pgvector."""

import asyncio
import os

import pytest
from ai_kit.vectors import SqlVectorStore
from service_kit.db import create_engine_and_sessions
from sqlalchemy import delete, select

from app.modules.interview_management.models import Document, DocumentChunk, DocumentRequirement
from app.modules.interview_management.repository import Repository
from tests.resume_builder.fakes import vector

URL = os.getenv("TEST_PGVECTOR_URL")
pytestmark = pytest.mark.skipif(not URL, reason="no test pgvector server")


def test_pieces_are_replaced_and_go_with_their_document():
    async def scenario():
        engine, sessions = create_engine_and_sessions(URL)
        repository, store = Repository(sessions), SqlVectorStore(sessions, DocumentChunk, "document_id")

        async def pieces():
            async with sessions() as session:
                return list(await session.scalars(select(DocumentChunk.content).order_by(DocumentChunk.content)))

        await repository.remove(Document)
        first, second = (Document(id=letter * 32, filename="f", sha256=letter * 64, size=1) for letter in "ab")
        await repository.add(first, second)
        await repository.add(DocumentRequirement(document_id=first.id, requirement_id="r" * 32))
        await store.replace(first.id, "m", ["python work", "sql"], [vector("python"), vector("sql")])
        await store.replace(second.id, "m", ["nursing"], [vector("nursing")])
        await store.replace(second.id, "m", ["nursing again"], [vector("nursing")])
        stored = await pieces()
        await store.delete(second.id)
        after_delete = await pieces()
        async with sessions.begin() as session:  # the database itself removes what belongs to a document
            await session.execute(delete(Document).where(Document.id == first.id))
        left = await pieces(), await repository.find(DocumentRequirement)
        await repository.remove(Document)
        await engine.dispose()
        return stored, after_delete, left

    stored, after_delete, left = asyncio.run(scenario())
    assert stored == ["nursing again", "python work", "sql"]
    assert after_delete == ["python work", "sql"] and left == ([], [])
