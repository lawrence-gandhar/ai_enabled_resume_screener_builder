"""Needs TEST_PGVECTOR_URL: a throwaway PostgreSQL, migrated to head. Row locks do nothing on SQLite."""

import asyncio
import os

import pytest
from service_kit.db import create_engine_and_sessions
from sqlalchemy import text

from app.modules.resume_builder.matching.models import CriterionAnswer
from app.modules.resume_builder.matching.ratings import RatingService
from app.modules.resume_builder.matching.repository import RatingRepository
from app.modules.resume_builder.models import Requirement, Resume
from app.modules.resume_builder.people.keys import criterion_key
from app.modules.resume_builder.people.models import Person
from app.modules.resume_builder.people.repository import PeopleRepository
from app.modules.resume_builder.repository import Repository

URL = os.getenv("TEST_PGVECTOR_URL")
pytestmark = pytest.mark.skipif(not URL, reason="no test PostgreSQL server")


def test_a_slower_refresh_cannot_overwrite_or_double_a_newer_one():
    async def scenario():
        engine, sessions = create_engine_and_sessions(URL)
        async with sessions.begin() as session:
            await session.execute(text("TRUNCATE resume, person, requirement CASCADE"))
        person = Person(name="Asha", email="asha@example.com")
        requirement = Requirement(title="APIs", must_have=["Builds APIs"], nice_to_have=[])
        async with sessions.begin() as session:
            session.add_all([person, requirement])
        resume = Resume(person_id=person.id, filename="a.pdf", sha256="a" * 64, size=1, status="ready",
                        extracted={"skills": []})
        async with sessions.begin() as session:
            session.add(resume)
        store = RatingRepository(sessions)
        await store.select(requirement.id, resume.id)
        service = RatingService(Repository(sessions), store, PeopleRepository(sessions), None, None)
        evaluate, computed, release = service.evaluate, asyncio.Event(), asyncio.Event()

        async def slow_first_time(*args):
            service.evaluate = evaluate
            found = await evaluate(*args)
            computed.set()
            await release.wait()
            return found

        service.evaluate = slow_first_time
        older = asyncio.create_task(service.refresh_person(person.id))
        await computed.wait()
        await store.save_answers(resume.id, [CriterionAnswer(
            resume_id=resume.id, key=criterion_key("Builds APIs"), text="Builds APIs", verdict="met", quote="q")])
        newer = asyncio.create_task(service.refresh_person(person.id))
        await asyncio.wait({newer}, timeout=1)
        release.set()
        await asyncio.wait_for(asyncio.gather(older, newer), timeout=30)
        rows = await store.ratings(requirement.id)
        await engine.dispose()
        return sorted((row.resume_id is None, row.score) for row in rows)

    assert asyncio.run(scenario()) == [(False, 10), (True, 10)]
