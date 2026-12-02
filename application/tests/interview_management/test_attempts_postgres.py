"""Things happening at the same moment, on a real PostgreSQL. Needs TEST_PGVECTOR_URL (throwaway)."""

import asyncio
import os

import pytest
from service_kit.audit.repository import SqlAuditRepository
from service_kit.audit.service import AuditService
from service_kit.db import create_engine_and_sessions

from app.modules.interview_management.models import Attempt, ExamSetup, Participant, Question
from tests.interview_management.test_attempts import Exam, right

URL = os.getenv("TEST_PGVECTOR_URL")
pytestmark = pytest.mark.skipif(not URL, reason="no test PostgreSQL server")


async def empty(repository):
    for model in (Participant, ExamSetup, Question):
        await repository.remove(model)


def concurrently(world, scenario):
    async def main():
        engine, sessions = create_engine_and_sessions(URL)
        services = world.services(sessions, AuditService(SqlAuditRepository(sessions)))
        await empty(services.repository)
        try:
            return await scenario(await Exam(services).prepare())
        finally:
            await empty(services.repository)
            await engine.dispose()

    return asyncio.run(main())


def test_many_starts_at_once_make_one_attempt(world):
    async def scenario(e):
        started = await asyncio.gather(*[e.attempts.start(e.asha, "a") for _ in range(8)])
        assert len({a.id for a in started}) == 1 and len(await e.s.repository.find(Attempt)) == 1

    concurrently(world, scenario)


def test_the_score_matches_the_answers_when_saving_and_submitting_race(world):
    async def scenario(e):
        for round_number in range(15):
            attempt, rows = await e.start()
            saves = [e.attempts.answer(e.asha.id, attempt.id, row.id, row.correct) for row in rows]
            before = round_number % (len(saves) + 1)
            await asyncio.gather(*saves[:before], e.attempts.submit(e.asha.id, attempt.id, {}), *saves[before:])
            done = await e.finished(attempt.id)
            stored = await e.attempts.questions(attempt.id)
            assert done.marks == sum(r.marks for r in stored if r.chosen == r.correct)
            await e.attempts.allow_retake("admin", attempt.id)

    concurrently(world, scenario)


def test_two_submissions_at_once_mark_once(world):
    async def scenario(e):
        attempt, rows = await e.start()
        await asyncio.gather(*[e.attempts.submit(e.asha.id, attempt.id, right(rows)) for _ in range(5)])
        assert (await e.finished(attempt.id)).marks == 3
        events = await e.s.audit.recent(50)  # the table also holds earlier tests' entries
        assert len([x for x in events if x.action == "test.submit" and x.detail["attempt_id"] == attempt.id]) == 1

    concurrently(world, scenario)
