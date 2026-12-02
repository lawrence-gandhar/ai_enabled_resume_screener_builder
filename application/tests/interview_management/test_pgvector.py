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


def test_the_nearest_pieces_come_only_from_the_documents_and_model_asked_for():
    async def scenario():
        engine, sessions = create_engine_and_sessions(URL)
        repository, store = Repository(sessions), SqlVectorStore(sessions, DocumentChunk, "document_id")
        await repository.remove(Document)
        one, two, three = (Document(id=letter * 32, filename="f", sha256=letter * 64, size=1) for letter in "abc")
        await repository.add(one, two, three)
        await store.replace(one.id, "m", ["python services", "nursing wards"],
                            [vector("python"), vector("nursing")])
        await store.replace(two.id, "old", ["python from an old model"], [vector("python")])
        await store.replace(three.id, "m", ["python elsewhere"], [vector("python")])
        found = await store.search([one.id, two.id], "m", vector("python"), 5)
        limited = await store.search([one.id], "m", vector("python"), 1)
        nothing = await store.search([], "m", vector("python"), 5)
        await repository.remove(Document)
        await engine.dispose()
        return found, limited, nothing

    found, limited, nothing = asyncio.run(scenario())
    assert [piece.content for piece in found] == ["python services", "nursing wards"]
    assert found[0].owner_id == "a" * 32
    assert [piece.content for piece in limited] == ["python services"] and nothing == []
