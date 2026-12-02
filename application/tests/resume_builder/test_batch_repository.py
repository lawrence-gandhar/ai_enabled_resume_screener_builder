import asyncio

from app.modules.resume_builder.batches.repository import BatchRepository
from service_kit.db import Base, create_engine_and_sessions


def scenario(world, body):
    async def main():
        engine, sessions = create_engine_and_sessions(world.settings.database_url.get_secret_value())
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        try:
            return await body(BatchRepository(sessions))
        finally:
            await engine.dispose()

    return asyncio.run(main())


def test_create_and_read_a_batch(world):
    async def body(batches):
        made = await batches.create("rate", ["r1", "r2"], ["q1"])
        found = await batches.get(made.id)
        return made, found

    made, found = scenario(world, body)
    assert found.kind == "rate" and found.resume_ids == ["r1", "r2"] and found.requirement_ids == ["q1"]
    assert (found.status, found.paused, found.done, found.failed, found.finished_at) == ("pending", False, 0, 0, None)


def test_change_returns_false_for_a_missing_batch(world):
    async def body(batches):
        made = await batches.create("analyze", ["r1"], [])
        return await batches.change(made.id, status="processing"), await batches.change("missing", status="processing")

    assert scenario(world, body) == (True, False)


def test_busy_resume_ids_lists_only_cvs_in_unfinished_batches(world):
    async def body(batches):
        running = await batches.create("analyze", ["r1", "r2"], [])
        paused = await batches.create("analyze", ["r3"], [])
        finished = await batches.create("analyze", ["r4"], [])
        await batches.change(running.id, status="processing")
        await batches.change(paused.id, status="paused", paused=True)
        await batches.change(finished.id, status="completed")
        return await batches.busy_resume_ids(["r1", "r3", "r4", "r5"])

    assert scenario(world, body) == {"r1", "r3"}


def test_latest_returns_the_newest_batch_of_a_kind(world):
    async def body(batches):
        await batches.create("analyze", ["r1"], [])
        newest = await batches.create("analyze", ["r2"], [])
        await batches.create("rate", ["r3"], ["q"])
        return newest.id, (await batches.latest("analyze")).id, await batches.latest("other")

    newest, latest, none = scenario(world, body)
    assert latest == newest and none is None


def test_bump_counts_each_outcome_once_and_refreshes_the_heartbeat(world):
    from datetime import UTC, datetime, timedelta

    async def body(batches):
        made = await batches.create("analyze", ["r1", "r2", "r3"], [])
        await batches.change(made.id, updated_at=datetime.now(UTC) - timedelta(hours=3))
        for status in ("done", "done", "failed", "skipped"):
            await batches.bump(made.id, status)
        return await batches.get(made.id)

    found = scenario(world, body)
    assert (found.done, found.failed) == (2, 1)
    assert datetime.now(UTC) - found.updated_at.replace(tzinfo=UTC) < timedelta(minutes=1)
