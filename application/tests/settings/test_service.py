"""Saving a draft, testing it, and reloading it as a numbered snapshot."""

import asyncio
import json
from dataclasses import dataclass, field

import pytest
from ai_kit.errors import Rejected
from ai_kit.llm.live import GatewayConfig
from service_kit.crypto import AesGcmCipher, Sealed
from service_kit.db import Base, create_engine_and_sessions
from sqlalchemy.exc import IntegrityError

from app.modules.settings.fields import FIELDS
from app.modules.settings.models import SettingDraft
from app.modules.settings.repository import SettingsRepository
from app.modules.settings.service import Draft, SettingsService, Status

ENV_CHAT_KEY, ENV_EMBED_KEY = "sk-chat-env-1111", "sk-embed-env-2222"
NEW_CHAT_KEY, NEW_EMBED_KEY = "sk-chat-new-9999", "sk-embed-new-8888"
PLAIN_KEYS = (ENV_CHAT_KEY, ENV_EMBED_KEY, NEW_CHAT_KEY, NEW_EMBED_KEY)
DEFAULTS = {
    "gateway_url": "http://gateway:4000", "chat_key": ENV_CHAT_KEY, "embed_key": ENV_EMBED_KEY,
    "chat_model": "chat-a", "embed_model": "embed-a", "timeout": "120", "context_size": "8192",
    "analysis_concurrency": "2", "max_upload_mb": "10", "max_pages": "20", "interview_max_pages": "100", "portal_url": "http://portal:8001",
}
ALL_FIELDS = frozenset(f.name for f in FIELDS)


def form(**changes: str) -> dict[str, str]:
    """The page as submitted: every value shown, both key boxes left empty unless given."""
    return {**DEFAULTS, "chat_key": "", "embed_key": "", **changes}


class RecordingAudit:
    def __init__(self) -> None:
        self.events: list[tuple] = []

    async def record(self, actor, action, target, outcome, detail=None) -> None:
        self.events.append((actor, action, target, outcome, detail))

    def of(self, action: str) -> list[tuple]:
        return [event for event in self.events if event[1] == action]


class FakeTester:
    def __init__(self, result: str | None = None) -> None:
        self.result, self.configs = result, []

    async def __call__(self, config: GatewayConfig) -> str | None:
        self.configs.append(config)
        return self.result


class CollidingRepository(SettingsRepository):
    """Another Reload took the same revision number first."""

    async def add_snapshot(self, values: dict, actor: str) -> int:
        raise IntegrityError("INSERT INTO setting_snapshot", {"values": json.dumps(values)}, Exception("UNIQUE"))


@dataclass
class World:
    repo: SettingsRepository
    sessions: object
    cipher: AesGcmCipher = field(default_factory=lambda: AesGcmCipher({"k": b"k" * 32}, "k"))
    audit: RecordingAudit = field(default_factory=RecordingAudit)
    tester: FakeTester = field(default_factory=FakeTester)
    defaults: dict = field(default_factory=lambda: dict(DEFAULTS))

    def service(self, repo=None, cipher=None) -> SettingsService:
        return SettingsService(repo or self.repo, cipher or self.cipher, self.audit, self.defaults, self.tester)

    def plain(self, row) -> str:
        return self.cipher.decrypt(Sealed(row.sealed_token, row.key_id), context=f"setting:{row.id}")


@pytest.fixture
def run(settings_values):
    def runner(scenario, **overrides):
        async def main():
            engine, sessions = create_engine_and_sessions(settings_values["database_url"])
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            try:
                return await scenario(World(SettingsRepository(sessions), sessions, **overrides))
            finally:
                await engine.dispose()

        return asyncio.run(main())

    return runner


def test_first_draft_is_seeded_from_env_with_keys_sealed(run):
    async def scenario(world):
        service = world.service()
        draft = await service.draft()
        rows = await world.repo.drafts()
        again = await service.draft()
        return world, draft, rows, again, await world.repo.drafts()

    world, draft, rows, again, rows_after = run(scenario)
    assert isinstance(draft, Draft)
    assert draft.values == {**DEFAULTS, "chat_key": "•••• 1111", "embed_key": "•••• 2222"}
    assert draft.from_env == ALL_FIELDS
    assert set(rows) == ALL_FIELDS
    for name, plain in (("chat_key", ENV_CHAT_KEY), ("embed_key", ENV_EMBED_KEY)):
        assert rows[name].value == "" and rows[name].key_id == "k"
        assert plain not in rows[name].sealed_token and world.plain(rows[name]) == plain
    assert again == draft
    assert rows_after["chat_key"].sealed_token == rows["chat_key"].sealed_token


def test_empty_key_box_keeps_the_stored_key(run):
    async def scenario(world):
        service = world.service()
        await service.draft()
        before = await world.repo.drafts()
        draft = await service.save("admin", form(chat_model="chat-b"))
        return world, before, await world.repo.drafts(), draft

    world, before, after, draft = run(scenario)
    for name in ("chat_key", "embed_key"):
        assert (after[name].sealed_token, after[name].key_id) == (before[name].sealed_token, before[name].key_id)
    assert world.plain(after["chat_key"]) == ENV_CHAT_KEY
    assert draft.values["chat_key"] == "•••• 1111" and draft.values["chat_model"] == "chat-b"
    assert draft.from_env == ALL_FIELDS - {"chat_model"}
    assert world.audit.of("settings.save") == [("admin", "settings.save", "settings", "success",
                                                {"fields": ["chat_model"]})]


def test_saving_values_only_never_drops_sealed_keys(run):
    """Drafts are written by merge, so every written row must be complete."""
    async def scenario(world):
        service = world.service()
        await service.save("admin", form(chat_key=NEW_CHAT_KEY, embed_key=NEW_EMBED_KEY))
        before = await world.repo.drafts()
        await service.save("other", form(timeout="300", portal_url="http://portal:9000"))
        return world, before, await world.repo.drafts()

    world, before, after = run(scenario)
    for name in ("chat_key", "embed_key"):
        assert (after[name].sealed_token, after[name].key_id) == (before[name].sealed_token, before[name].key_id)
        assert after[name].from_env is False and after[name].updated_by == "admin"
    assert world.plain(after["chat_key"]) == NEW_CHAT_KEY and world.plain(after["embed_key"]) == NEW_EMBED_KEY
    assert after["timeout"].value == "300" and after["timeout"].updated_by == "other"
    assert after["chat_model"].from_env is True and after["chat_model"].value == "chat-a"


def test_first_save_with_no_key_and_empty_box_leaves_key_empty(run):
    async def scenario(world):
        draft = await world.service().save("admin", form())
        return draft, await world.repo.drafts()

    draft, rows = run(scenario, defaults={**DEFAULTS, "chat_key": "", "embed_key": ""})
    assert draft.values["chat_key"] == "" and draft.values["embed_key"] == ""
    assert rows["chat_key"].sealed_token == "" and rows["embed_key"].sealed_token == ""


def test_new_key_replaces_the_stored_one(run):
    async def scenario(world):
        service = world.service()
        before = await service.draft()
        draft = await service.save("admin", form(chat_key=NEW_CHAT_KEY))
        return world, before, draft, await world.repo.drafts()

    world, before, draft, rows = run(scenario)
    assert before.values["chat_key"] == "•••• 1111"
    assert draft.values["chat_key"] == "•••• 9999" and draft.values["embed_key"] == "•••• 2222"
    assert world.plain(rows["chat_key"]) == NEW_CHAT_KEY and world.plain(rows["embed_key"]) == ENV_EMBED_KEY
    assert draft.from_env == ALL_FIELDS - {"chat_key"}
    assert world.audit.of("settings.save")[-1][4] == {"fields": ["chat_key"]}


def test_save_with_bad_values_raises_field_errors_and_stores_nothing(run):
    async def scenario(world):
        service = world.service()
        await service.draft()
        with pytest.raises(Rejected) as refused:
            await service.save("admin", form(timeout="1", chat_key=NEW_CHAT_KEY))
        return world, refused.value, await world.repo.drafts()

    world, refused, rows = run(scenario)
    assert refused.code == "invalid" and set(refused.errors) == {"timeout"}
    assert rows["timeout"].value == "120" and world.plain(rows["chat_key"]) == ENV_CHAT_KEY
    assert world.audit.of("settings.save") == []


def test_save_applies_nothing_until_reload(run):
    async def scenario(world):
        service = world.service()
        await service.draft()
        fresh = await service.status()
        await service.save("admin", form(chat_model="chat-b"))
        return fresh, await service.status(), await world.repo.latest_revision()

    fresh, saved, revision = run(scenario)
    assert fresh == Status(live_revision=0, pending=False, embed_model_changed=False)
    assert saved == Status(live_revision=0, pending=True, embed_model_changed=False)
    assert revision == 0


def test_reload_writes_a_snapshot_with_sealed_keys(run):
    async def scenario(world):
        service = world.service()
        await service.save("admin", form(chat_key=NEW_CHAT_KEY, chat_model="chat-b"))
        revision = await service.reload("admin")
        return revision, await world.repo.latest_snapshot(), await world.repo.drafts(), await service.status()

    revision, snapshot, rows, status = run(scenario)
    assert revision == 1 and snapshot.revision == 1 and snapshot.created_by == "admin"
    stored = json.dumps(snapshot.values)
    assert not any(plain in stored for plain in PLAIN_KEYS)
    assert set(snapshot.values) == ALL_FIELDS
    assert snapshot.values["chat_key"] == {"token": rows["chat_key"].sealed_token, "key_id": "k"}
    assert snapshot.values["chat_model"] == {"value": "chat-b"}
    assert status == Status(live_revision=1, pending=False, embed_model_changed=False)


def test_test_checks_the_draft_values_and_is_audited(run):
    async def scenario(world):
        service = world.service()
        await service.save("admin", form(chat_key=NEW_CHAT_KEY, timeout="300"))
        passed = await service.test("admin")
        world.tester.result = "model_unreachable"
        failed = await service.test("admin")
        return world, passed, failed

    world, passed, failed = run(scenario)
    assert passed is None and failed == "model_unreachable"
    assert world.tester.configs[0] == GatewayConfig("http://gateway:4000", NEW_CHAT_KEY, ENV_EMBED_KEY,
                                                    "chat-a", "embed-a", 300)
    assert world.audit.of("settings.test") == [
        ("admin", "settings.test", "settings", "success", None),
        ("admin", "settings.test", "settings", "failure", {"code": "model_unreachable"}),
    ]


def test_failed_test_blocks_reload(run):
    async def scenario(world):
        service = world.service()
        await service.save("admin", form(chat_model="chat-b"))
        with pytest.raises(Rejected) as refused:
            await service.reload("admin")
        return world, refused.value, await world.repo.latest_revision()

    world, refused, revision = run(scenario, tester=FakeTester("model_unauthorized"))
    assert refused.code == "test_failed" and refused.errors == {"reload": "model_unauthorized"}
    assert revision == 0
    assert world.audit.of("settings.reload") == [
        ("admin", "settings.reload", "settings", "blocked", {"anyway": False, "code": "model_unauthorized"})]


def test_reload_anyway_applies_and_is_audited(run):
    async def scenario(world):
        service = world.service()
        await service.save("admin", form(chat_model="chat-b"))
        revision = await service.reload("admin", anyway=True)
        return world, revision, await world.repo.latest_revision()

    world, revision, latest = run(scenario, tester=FakeTester("model_missing"))
    assert revision == latest == 1
    assert world.audit.of("settings.reload") == [
        ("admin", "settings.reload", "settings", "success", {"revision": 1, "anyway": True, "code": "model_missing"})]


def test_reload_without_changes_makes_no_new_revision(run):
    async def scenario(world):
        service = world.service()
        first = await service.reload("admin")
        second = await service.reload("admin")
        await service.save("admin", form())
        third = await service.reload("admin")
        await service.save("admin", form(max_pages="30"))
        fourth = await service.reload("admin")
        return world, (first, second, third, fourth), await world.repo.latest_revision()

    world, revisions, latest = run(scenario)
    assert revisions == (1, 1, 1, 2) and latest == 2
    assert {event[3] for event in world.audit.of("settings.reload")} == {"success"}
    assert [event[4] for event in world.audit.of("settings.reload")] == [
        {"revision": 1, "anyway": False}, {"revision": 1, "anyway": False, "unchanged": True},
        {"revision": 1, "anyway": False, "unchanged": True}, {"revision": 2, "anyway": False}]


def test_embed_model_change_is_reported(run):
    async def scenario(world):
        service = world.service()
        fresh = await service.status()
        await service.save("admin", form(embed_model="embed-b"))
        before_reload = await service.status()
        await service.reload("admin")
        after_reload = await service.status()
        await service.save("admin", form(embed_model="embed-c"))
        return fresh, before_reload, after_reload, await service.status()

    fresh, before_reload, after_reload, changed_again = run(scenario)
    assert fresh == Status(live_revision=0, pending=False, embed_model_changed=False)
    assert before_reload.embed_model_changed is True
    assert after_reload == Status(live_revision=1, pending=False, embed_model_changed=False)
    assert changed_again.embed_model_changed is True and changed_again.pending is True


def test_unreadable_key_never_falls_back_to_env(run):
    async def scenario(world):
        await world.service().draft()
        other = world.service(cipher=AesGcmCipher({"k": b"j" * 32}, "k"))
        return world, await other.draft(), await other.test("admin")

    world, draft, code = run(scenario)
    assert draft.values["chat_key"] == "" and draft.values["embed_key"] == ""
    assert code == "model_keys_unreadable" and world.tester.configs == []


def test_colliding_reload_is_refused_as_busy(run):
    async def scenario(world):
        await world.service().save("admin", form(chat_key=NEW_CHAT_KEY))
        with pytest.raises(Rejected) as refused:
            await world.service(repo=CollidingRepository(world.sessions)).reload("admin")
        return world, refused.value, await world.repo.drafts()

    world, refused, rows = run(scenario)
    assert refused.code == "busy" and refused.errors == {"reload": "reload_busy"}
    assert refused.__cause__ is None and refused.__suppress_context__
    assert rows["chat_key"].sealed_token not in str(refused) + str(refused.errors)
    assert world.audit.of("settings.reload")[-1][3:] == ("failure", {"anyway": False, "reason": "collision"})


def test_keys_never_appear_in_audit_detail_or_draft_values(run):
    async def scenario(world):
        service = world.service()
        seeded = await service.draft()
        saved = await service.save("admin", form(chat_key=NEW_CHAT_KEY, embed_key=NEW_EMBED_KEY))
        await service.test("admin")
        await service.reload("admin")
        world.tester.result = "model_unauthorized"
        await service.save("admin", form(chat_model="chat-b"))
        with pytest.raises(Rejected) as refused:
            await service.reload("admin")
        return world, seeded, saved, refused.value

    world, seeded, saved, refused = run(scenario)
    shown = repr(world.audit.events) + repr(seeded) + repr(saved) + repr(refused.errors) + str(refused)
    assert not any(plain in shown for plain in PLAIN_KEYS)
    assert not any(plain[-5:] in shown for plain in PLAIN_KEYS)  # never more than the last four


def test_short_key_is_never_shown_whole(run):
    async def scenario(world):
        return await world.service().save("admin", form(chat_key="abcd", embed_key="abcde"))

    draft = run(scenario)
    assert draft.values["chat_key"] == "•••• " and draft.values["embed_key"] == "•••• bcde"


def test_draft_says_when_stored_keys_cannot_be_read(run):
    async def scenario(world):
        readable = await world.service().draft()
        other = world.service(cipher=AesGcmCipher({"k": b"j" * 32}, "k"))
        return readable, await other.draft()

    readable, unreadable = run(scenario)
    assert readable.keys_unreadable is False
    assert unreadable.keys_unreadable is True


def test_keys_are_sealed_with_their_setting_context():
    from app.modules.settings.service import setting_context

    assert setting_context("chat_key") == "setting:chat_key"


def snapshot_values(**changes):
    """A complete snapshot as Reload stores it, with keys as tokens, for tests that write one directly."""
    cipher = AesGcmCipher({"k": b"k" * 32}, "k")
    values = {name: {"value": value} for name, value in DEFAULTS.items() if name not in ("chat_key", "embed_key")}
    for name, key in (("chat_key", "sk-chat-snap-5555"), ("embed_key", "sk-embed-snap-6666")):
        sealed = cipher.encrypt(key, context=f"setting:{name}")
        values[name] = {"token": sealed.token, "key_id": sealed.key_id}
    return values | changes


def test_empty_draft_table_is_seeded_from_the_latest_snapshot_not_env(run):
    async def scenario(world):
        values = snapshot_values(gateway_url={"value": "http://db-gateway:9000"})
        await world.repo.add_snapshot(values, "admin")
        service = world.service()
        draft = await service.draft()
        return world, draft, await world.repo.drafts(), await service.status()

    world, draft, rows, status = run(scenario)
    assert draft.values["gateway_url"] == "http://db-gateway:9000"
    assert draft.values["chat_key"] == "•••• 5555" and draft.values["embed_key"] == "•••• 6666"
    assert draft.from_env == frozenset()
    assert world.plain(rows["chat_key"]) == "sk-chat-snap-5555" and rows["chat_key"].key_id == "k"
    assert not status.pending


def test_reload_after_a_lost_draft_table_keeps_the_database_settings(run):
    async def scenario(world):
        values = snapshot_values(gateway_url={"value": "http://db-gateway:9000"})
        await world.repo.add_snapshot(values, "admin")
        service = world.service()
        revision = await service.reload("admin")
        return revision, await world.repo.latest_snapshot()

    revision, latest = run(scenario)
    assert revision == 1 and latest.values["gateway_url"] == {"value": "http://db-gateway:9000"}


def test_a_draft_missing_a_field_is_filled_from_env(run):
    async def scenario(world):
        service = world.service()
        await service.draft()
        async with world.sessions.begin() as session:
            await session.delete(await session.get(SettingDraft, "interview_max_pages"))
            await session.delete(await session.get(SettingDraft, "embed_key"))
        draft = await service.draft()
        return world, draft, await world.repo.drafts()

    world, draft, rows = run(scenario)
    assert draft.values["interview_max_pages"] == DEFAULTS["interview_max_pages"]
    assert draft.values["embed_key"] == "•••• 2222"
    assert set(rows) == ALL_FIELDS and world.plain(rows["embed_key"]) == ENV_EMBED_KEY


def test_a_snapshot_missing_a_field_still_seeds_and_reloads(run):
    async def scenario(world):
        values = snapshot_values()
        del values["interview_max_pages"], values["embed_key"]
        await world.repo.add_snapshot(values, "admin")
        service = world.service()
        draft = await service.draft()
        await service.reload("admin")
        return draft, await world.repo.latest_snapshot()

    draft, latest = run(scenario)
    assert draft.values["interview_max_pages"] == DEFAULTS["interview_max_pages"]
    assert draft.values["embed_key"] == "•••• 2222"
    assert set(latest.values) == ALL_FIELDS


def test_two_first_openings_at_once_do_not_conflict(run):
    async def scenario(world):
        results = await asyncio.gather(*(world.service().draft() for _ in range(4)))
        return results, await world.repo.drafts()

    results, rows = run(scenario)
    assert all(r.values == results[0].values for r in results) and set(rows) == ALL_FIELDS


def test_a_racing_seed_that_hits_a_conflict_is_ignored(run):
    class RacingRepository(SettingsRepository):
        """Another tab seeds between this tab's read and its insert."""

        async def drafts(self):
            rows = await super().drafts()
            if not rows and not getattr(self, "raced", False):
                self.raced = True
                await SettingsRepository.seed_drafts(self, [SettingDraft(id="gateway_url", value="http://x:1",
                                                                          from_env=True)])
            return rows

    async def scenario(world):
        service = world.service(repo=RacingRepository(world.sessions))
        return await service.draft()

    draft = run(scenario)
    assert draft.values["timeout"] == DEFAULTS["timeout"]
