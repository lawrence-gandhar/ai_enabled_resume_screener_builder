"""Settings read live: cached values, reloaded only when the latest revision changes."""

import asyncio

import pytest
from types import SimpleNamespace

from service_kit.crypto import AesGcmCipher
from service_kit.db import Base, create_engine_and_sessions

from app.modules.settings.live import SnapshotLive
from app.modules.settings.repository import SettingsRepository
from app.modules.settings.service import SettingsService
from tests.settings.test_service import DEFAULTS, ENV_CHAT_KEY, ENV_EMBED_KEY, FakeTester, RecordingAudit, form

CIPHER = AesGcmCipher({"k": b"k" * 32}, "k")


class CountingRepository(SettingsRepository):
    snapshot_reads = 0

    async def latest_snapshot(self):
        self.snapshot_reads += 1
        return await super().latest_snapshot()


def scenario_runner(settings_values, scenario):
    async def main():
        engine, sessions = create_engine_and_sessions(settings_values["database_url"])
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        try:
            repo = CountingRepository(sessions)
            service = SettingsService(repo, CIPHER, RecordingAudit(), dict(DEFAULTS), FakeTester())
            live = SnapshotLive(repo, CIPHER, dict(DEFAULTS))
            return await scenario(repo, service, live)
        finally:
            await engine.dispose()

    return asyncio.run(main())


async def publish(service, **changes):
    await service.save("admin", form(**changes))
    return await service.reload("admin")


def test_values_come_from_env_defaults_before_any_snapshot(settings_values):
    async def scenario(repo, service, live):
        await live.refresh()
        return live.current()

    values = scenario_runner(settings_values, scenario)
    assert values.revision == 0
    assert values.gateway.url == DEFAULTS["gateway_url"]
    assert (values.gateway.chat_key, values.gateway.embed_key) == (ENV_CHAT_KEY, ENV_EMBED_KEY)
    assert not values.gateway.keys_unreadable
    assert (values.context_size, values.max_upload_mb, values.max_pages, values.interview_max_pages) == (8192, 10, 20, 100)
    assert values.portal_url == DEFAULTS["portal_url"]


def test_refresh_picks_up_a_new_revision(settings_values):
    async def scenario(repo, service, live):
        await publish(service, max_pages="30", chat_key="sk-new-key-7777")
        await live.refresh()
        first = live.current()
        await publish(service, max_pages="40")
        await live.refresh()
        return first, live.current()

    first, second = scenario_runner(settings_values, scenario)
    assert (first.revision, first.max_pages, first.gateway.chat_key) == (1, 30, "sk-new-key-7777")
    assert (second.revision, second.max_pages, second.gateway.chat_key) == (2, 40, "sk-new-key-7777")


def test_refresh_does_not_reload_when_the_revision_is_unchanged(settings_values):
    async def scenario(repo, service, live):
        await publish(service)
        await live.refresh()
        reads = repo.snapshot_reads
        await live.refresh()
        await live.refresh()
        return reads, repo.snapshot_reads

    before, after = scenario_runner(settings_values, scenario)
    assert after == before


def test_snapshot_wins_over_env_after_reload(settings_values):
    async def scenario(repo, service, live):
        await publish(service, max_upload_mb="55", portal_url="http://other:9000", context_size="4096")
        await live.refresh()
        return live.current()

    values = scenario_runner(settings_values, scenario)
    assert (values.max_upload_mb, values.portal_url, values.context_size) == (55, "http://other:9000", 4096)


def test_undecryptable_key_marks_keys_unreadable_and_never_uses_env_keys(settings_values):
    async def scenario(repo, service, live):
        await publish(service)
        other = SnapshotLive(repo, AesGcmCipher({"k": b"z" * 32}, "k"), dict(DEFAULTS))
        await other.refresh()
        return other.current()

    values = scenario_runner(settings_values, scenario)
    assert values.gateway.keys_unreadable
    assert (values.gateway.chat_key, values.gateway.embed_key) == ("", "")
    assert values.revision == 1


def test_view_reads_live_values_and_passes_other_attributes_to_base(settings_values):
    async def scenario(repo, service, live):
        await publish(service, max_upload_mb="77", max_pages="31", interview_max_pages="310",
                      portal_url="http://p:1", context_size="4096")
        await live.refresh()
        base = SimpleNamespace(max_upload_mb=1, max_pages=1, interview_max_pages=1, portal_url="x",
                               llm_context_size=1, text_limit=1, database_url="sqlite://")
        return live.view(base)

    view = scenario_runner(settings_values, scenario)
    assert (view.max_upload_mb, view.max_pages, view.interview_max_pages) == (77, 31, 310)
    assert (view.portal_url, view.llm_context_size) == ("http://p:1", 4096)
    assert view.database_url == "sqlite://"


def test_view_text_limit_follows_context_size(settings_values):
    async def scenario(repo, service, live):
        view = live.view(SimpleNamespace())
        before = view.text_limit
        await publish(service, context_size="4096")
        await live.refresh()
        return before, view.text_limit

    before, after = scenario_runner(settings_values, scenario)
    assert (before, after) == (16384, 8192)


def test_view_never_looks_up_private_names():
    from app.modules.settings.live import LiveView

    half_built = LiveView.__new__(LiveView)  # as copy and pickle make it, before __init__
    with pytest.raises(AttributeError):
        getattr(half_built, "_live")
    with pytest.raises(AttributeError):
        getattr(half_built, "_anything")


class HeldRepository(CountingRepository):
    """Once held, the next snapshot read waits, as a slow request does, until it is let go."""

    def __init__(self, sessions) -> None:
        super().__init__(sessions)
        self.read, self.release, self.hold = asyncio.Event(), asyncio.Event(), False

    async def latest_snapshot(self):
        snapshot = await super().latest_snapshot()
        if self.hold:
            self.hold = False
            self.read.set()
            await self.release.wait()
        return snapshot


def test_a_slow_refresh_never_puts_back_an_older_snapshot(settings_values):
    async def main():
        engine, sessions = create_engine_and_sessions(settings_values["database_url"])
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        try:
            repo = HeldRepository(sessions)
            service = SettingsService(repo, CIPHER, RecordingAudit(), dict(DEFAULTS), FakeTester())
            live = SnapshotLive(repo, CIPHER, dict(DEFAULTS))
            await publish(service, max_pages="30")
            repo.hold = True
            slow = asyncio.create_task(live.refresh())  # reads revision 1, then waits
            await repo.read.wait()
            await publish(service, max_pages="40")
            await live.refresh()  # a faster request applies revision 2
            repo.release.set()
            await slow  # the slow one finishes with revision 1 in hand
            return live.current()
        finally:
            await engine.dispose()

    values = asyncio.run(main())
    assert (values.revision, values.max_pages) == (2, 40)


def test_a_snapshot_that_cannot_be_built_raises_and_keeps_the_last_good_values(settings_values):
    async def scenario(repo, service, live):
        await publish(service)
        await live.refresh()
        good = live.current()
        broken = {name: {"value": value} for name, value in DEFAULTS.items() if name not in ("chat_key", "embed_key")}
        broken |= {"timeout": {"value": "not-a-number"}, "chat_key": {"token": "", "key_id": ""},
                   "embed_key": {"token": "", "key_id": ""}}
        await repo.add_snapshot(broken, "admin")
        with pytest.raises(ValueError):
            await live.refresh()
        return good, live.current()

    good, after = scenario_runner(settings_values, scenario)
    assert after is good


def test_analysis_concurrency_is_live_and_falls_back_to_the_env_value(settings_values):
    async def scenario(repo, service, live):
        before = live.current().analysis_concurrency
        await publish(service, analysis_concurrency="6")
        await live.refresh()
        view = live.view(SimpleNamespace(analysis_concurrency=1))
        older = SnapshotLive(repo, CIPHER, {**DEFAULTS, "analysis_concurrency": "7"})._build(
            1, {name: {"value": value} for name, value in DEFAULTS.items() if name != "analysis_concurrency"})
        return before, live.current().analysis_concurrency, view.analysis_concurrency, older.analysis_concurrency

    assert scenario_runner(settings_values, scenario) == (2, 6, 6, 7)
