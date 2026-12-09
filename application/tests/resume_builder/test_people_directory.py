"""Putting someone on the People list from another module."""

import asyncio

from service_kit.db import Base, create_engine_and_sessions
from sqlalchemy import select

from app.modules.resume_builder.people.directory import PersonDirectory
from app.modules.resume_builder.people.models import Person


def test_a_person_is_added_once_per_email_and_an_address_less_name_is_still_added(tmp_path):
    async def scenario():
        engine, sessions = create_engine_and_sessions(f"sqlite+aiosqlite:///{tmp_path}/d.db")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        directory = PersonDirectory(sessions)
        await directory.ensure(" Asha Rao ", "Asha@X.com")
        await directory.ensure("Asha again", "asha@x.com")  # the address is taken: left as it is
        await directory.ensure("Cleo", "cleo")  # not an address: no email to match a CV by
        async with sessions() as session:
            rows = [(p.name, p.email) for p in await session.scalars(select(Person).order_by(Person.pk))]
        await engine.dispose()
        return rows

    assert asyncio.run(scenario()) == [("Asha Rao", "asha@x.com"), ("Cleo", None)]
