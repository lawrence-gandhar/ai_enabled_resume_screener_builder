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


def test_a_new_batch_has_a_waiting_item_per_cv(world):
    async def body(batches):
        made = await batches.create("rate", ["r1", "r2", "r2"], [])
        return await batches.items(made.id, 10)

    items = scenario(world, body)
    assert sorted((i.resume_id, i.state) for i in items) == [("r1", "waiting"), ("r2", "waiting")]


def test_activity_follows_a_cv_through_its_steps(world):
    async def body(batches):
        made = await batches.create("rate", ["r1"], [])
        seen = []
        for event, attempt in (("start", 1), ("retry", 2), ("paused", 1)):
            await batches.activity(made.id, "r1", "extract", event, attempt)
            [item] = await batches.items(made.id, 10)
            seen.append((item.step, item.state, item.attempt, item.started_at is not None))
        await batches.finish_item(made.id, "r1", "failed", "model_timeout")
        [item] = await batches.items(made.id, 10)
        return seen, (item.state, item.error_code)

    seen, finished = scenario(world, body)
    assert seen == [("extract", "running", 1, True), ("extract", "retrying", 2, True), ("extract", "paused", 2, True)]
    assert finished == ("failed", "model_timeout")


def test_items_list_the_cvs_at_work_first_and_respect_the_limit(world):
    async def body(batches):
        made = await batches.create("rate", ["a", "b", "c", "d"], [])
        await batches.finish_item(made.id, "a", "done")
        await batches.finish_item(made.id, "b", "failed", "x")
        await batches.activity(made.id, "c", "rate", "start")
        return [i.resume_id for i in await batches.items(made.id, 3)]

    assert scenario(world, body) == ["c", "b", "d"]


def test_retry_gives_failed_cvs_a_fresh_turn_and_keeps_the_rest(world):
    async def body(batches):
        made = await batches.create("rate", ["a", "b"], [])
        await batches.finish_item(made.id, "a", "failed", "x")
        await batches.finish_item(made.id, "b", "done")
        await batches.reset_failed_items(made.id)
        return {i.resume_id: (i.state, i.error_code) for i in await batches.items(made.id, 10)}

    assert scenario(world, body) == {"a": ("waiting", ""), "b": ("done", "")}


def test_activity_for_a_missing_cv_changes_nothing(world):
    async def body(batches):
        made = await batches.create("rate", ["a"], [])
        await batches.activity(made.id, "nobody", "rate", "start")
        return [i.state for i in await batches.items(made.id, 10)]

    assert scenario(world, body) == ["waiting"]


def test_detail_is_shown_then_cleared_when_the_next_step_starts(world):
    async def body(batches):
        made = await batches.create("rate", ["r1"], [])
        await batches.activity(made.id, "r1", "rate", "start")
        await batches.detail(made.id, "r1", "judging part 2 of 3")
        [shown] = await batches.items(made.id, 10)
        await batches.activity(made.id, "r1", "embed", "start")
        [cleared] = await batches.items(made.id, 10)
        await batches.detail(made.id, "nobody", "ignored")
        return shown.detail, cleared.detail

    assert scenario(world, body) == ("judging part 2 of 3", "")
