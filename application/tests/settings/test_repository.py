"""The settings tables: drafts upsert by name and snapshots are numbered in order."""

import asyncio

import pytest
from service_kit.db import Base, create_engine_and_sessions

from app.modules.settings.models import SettingDraft
from app.modules.settings.repository import SettingsRepository


@pytest.fixture
def run(settings_values):
    def runner(scenario):
        async def main():
            engine, sessions = create_engine_and_sessions(settings_values["database_url"])
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            try:
                return await scenario(SettingsRepository(sessions))
            finally:
                await engine.dispose()

        return asyncio.run(main())

    return runner


def test_put_drafts_upserts_by_name(run):
    async def scenario(repo):
        await repo.put_drafts([SettingDraft(id="a", value="1", updated_by="x"), SettingDraft(id="b", value="2")])
        await repo.put_drafts([SettingDraft(id="a", value="3", updated_by="y")])
        return await repo.drafts()

    drafts = run(scenario)
    assert set(drafts) == {"a", "b"}
    assert drafts["a"].value == "3" and drafts["a"].updated_by == "y" and drafts["b"].value == "2"


def test_latest_revision_is_zero_without_snapshots(run):
    async def scenario(repo):
        return await repo.latest_revision(), await repo.latest_snapshot()

    assert run(scenario) == (0, None)


def test_add_snapshot_numbers_revisions_in_order(run):
    async def scenario(repo):
        first = await repo.add_snapshot({"a": {"value": "1"}}, "me")
        second = await repo.add_snapshot({"k": {"token": "t", "key_id": "i"}}, "you")
        latest = await repo.latest_snapshot()
        return first, second, latest.values, latest.created_by, await repo.latest_revision()

    assert run(scenario) == (1, 2, {"k": {"token": "t", "key_id": "i"}}, "you", 2)
