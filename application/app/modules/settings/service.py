"""Rules for the settings: save a draft, test it against the gateway, and reload it as a numbered snapshot.

A key is held only as a sealed token. It is opened to test the gateway and to show its last four
characters, and is never audited, logged or put in an error."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from ai_kit.errors import Rejected
from ai_kit.llm.live import GatewayConfig
from service_kit.audit.service import AuditService
from service_kit.crypto import DecryptionError, Sealed, SecretCipher
from sqlalchemy.exc import IntegrityError

from app.modules.settings.fields import FIELDS, KEY_FIELDS, validate
from app.modules.settings.models import SettingDraft
from app.modules.settings.repository import SettingsRepository

Tester = Callable[[GatewayConfig], Awaitable[str | None]]
"""Checks a gateway configuration; returns a ModelError code, or None when it works."""

TARGET = "settings"
MASK = "•••• "


@dataclass(frozen=True)
class Draft:
    """The draft as shown to people. Keys appear only as the mask and their last four characters."""

    values: dict[str, str]
    from_env: frozenset[str]
    keys_unreadable: bool = False  # a stored key cannot be decrypted; the admin enters it again


@dataclass(frozen=True)
class Status:
    live_revision: int
    pending: bool  # the draft differs from the live snapshot
    embed_model_changed: bool  # applying the draft changes the embedding model


def setting_context(name: str) -> str:
    """What a key is sealed with, so a token cannot be moved to another setting."""
    return f"setting:{name}"


def _mask(key: str) -> str:
    """The mask and the last four characters; a key that short shows the mask alone."""
    if not key:
        return ""
    return MASK + key[-4:] if len(key) > 4 else MASK


def _stored(row: SettingDraft) -> dict[str, str]:
    """One field as a snapshot holds it. Comparing tokens is enough: an unchanged key keeps its token."""
    if row.id in KEY_FIELDS:
        return {"token": row.sealed_token, "key_id": row.key_id}
    return {"value": row.value}


def _copy(row: SettingDraft, **changes) -> SettingDraft:
    """A complete row for the upsert, so a merge never blanks a column that was not changed."""
    values = {"id": row.id, "value": row.value, "sealed_token": row.sealed_token, "key_id": row.key_id,
              "from_env": row.from_env, "updated_by": row.updated_by}
    return SettingDraft(**(values | changes))


class SettingsService:
    def __init__(self, repository: SettingsRepository, cipher: SecretCipher, audit: AuditService,
                 defaults: dict[str, str], tester: Tester) -> None:
        self._repository, self._cipher, self._audit = repository, cipher, audit
        self._defaults, self._tester = defaults, tester

    async def draft(self) -> Draft:
        return self._view(await self._rows())

    async def save(self, actor: str, form: dict[str, str]) -> Draft:
        clean = validate(form)
        rows = await self._rows()
        changed: list[SettingDraft] = []
        for field in FIELDS:
            row, new = rows[field.name], clean[field.name]
            if field.name in KEY_FIELDS:
                if not new:
                    continue  # an empty key box keeps the stored key
                sealed = self._cipher.encrypt(new, context=setting_context(field.name))
                update = {"sealed_token": sealed.token, "key_id": sealed.key_id}
            elif new != row.value:
                update = {"value": new}
            else:
                continue
            changed.append(_copy(row, **update, from_env=False, updated_by=actor))
        if changed:
            await self._repository.put_drafts(changed)
            rows |= {row.id: row for row in changed}
        await self._audit.record(actor, "settings.save", TARGET, "success", {"fields": [row.id for row in changed]})
        return self._view(rows)

    async def test(self, actor: str) -> str | None:
        code = await self._check(await self._rows())
        await self._audit.record(actor, "settings.test", TARGET, "failure" if code else "success",
                                 {"code": code} if code else None)
        return code

    async def reload(self, actor: str, *, anyway: bool = False) -> int:
        rows = await self._rows()
        code = await self._check(rows)
        detail = {"anyway": anyway} | ({"code": code} if code else {})
        if code and not anyway:
            await self._audit.record(actor, "settings.reload", TARGET, "blocked", detail)
            raise Rejected("test_failed", errors={"reload": code})
        values = {name: _stored(row) for name, row in rows.items()}
        latest = await self._repository.latest_snapshot()
        if latest is not None and latest.values == values:
            await self._audit.record(actor, "settings.reload", TARGET, "success",
                                     {"revision": latest.revision, **detail, "unchanged": True})
            return latest.revision
        try:
            revision = await self._repository.add_snapshot(values, actor)
        except IntegrityError:
            # Two Reloads chose the same revision number; the statement holds sealed tokens, so drop it.
            await self._audit.record(actor, "settings.reload", TARGET, "failure", detail | {"reason": "collision"})
            raise Rejected("busy", errors={"reload": "reload_busy"}) from None
        await self._audit.record(actor, "settings.reload", TARGET, "success", {"revision": revision, **detail})
        return revision

    async def status(self) -> Status:
        rows = await self._repository.drafts()
        latest = await self._repository.latest_snapshot()
        if latest is None:
            live_embed = self._defaults.get("embed_model", "")
            pending = any(not row.from_env for row in rows.values())
        else:
            live_embed = latest.values.get("embed_model", {}).get("value", "")
            pending = bool(rows) and {name: _stored(row) for name, row in rows.items()} != latest.values
        draft_embed = rows["embed_model"].value if "embed_model" in rows else live_embed
        return Status(latest.revision if latest else 0, pending, draft_embed != live_embed)

    async def _rows(self) -> dict[str, SettingDraft]:
        """The draft. Fields it lacks (first start, a lost table, a field added later) are seeded from the
        latest snapshot when it has them, otherwise from .env."""
        rows = await self._repository.drafts()
        missing = [field.name for field in FIELDS if field.name not in rows]
        if not missing:
            return rows
        latest = await self._repository.latest_snapshot()
        stored = latest.values if latest is not None else {}
        seeded = [self._from_snapshot(name, stored[name]) if name in stored else
                  self._seed(name, self._defaults.get(name, "")) for name in missing]
        await self._repository.seed_drafts(seeded)
        return {row.id: row for row in seeded} | await self._repository.drafts()

    def _from_snapshot(self, name: str, entry: dict) -> SettingDraft:
        """A draft row holding what the snapshot holds, a key still as its token."""
        if name in KEY_FIELDS:
            return SettingDraft(id=name, value="", sealed_token=entry.get("token", ""),
                                key_id=entry.get("key_id", ""), from_env=False, updated_by="")
        return SettingDraft(id=name, value=entry.get("value", ""), sealed_token="", key_id="", from_env=False,
                            updated_by="")

    def _seed(self, name: str, value: str) -> SettingDraft:
        if name in KEY_FIELDS:
            sealed = self._cipher.encrypt(value, context=setting_context(name)) if value else Sealed("", "")
            return SettingDraft(id=name, value="", sealed_token=sealed.token, key_id=sealed.key_id,
                                from_env=True, updated_by="")
        return SettingDraft(id=name, value=value, sealed_token="", key_id="", from_env=True, updated_by="")

    def _key(self, row: SettingDraft) -> str:
        """The plain key; empty when none is stored. Raises DecryptionError when it cannot be opened."""
        if not row.sealed_token:
            return ""
        return self._cipher.decrypt(Sealed(row.sealed_token, row.key_id), context=setting_context(row.id))

    def _view(self, rows: dict[str, SettingDraft]) -> Draft:
        values, unreadable = {}, False
        for field in FIELDS:
            row = rows[field.name]
            if field.name in KEY_FIELDS:
                try:
                    key = self._key(row)
                except DecryptionError:
                    key, unreadable = "", True  # never fall back to .env; the admin enters the key again
                values[field.name] = _mask(key)
            else:
                values[field.name] = row.value
        return Draft(values, frozenset(name for name, row in rows.items() if row.from_env), unreadable)

    def _config(self, rows: dict[str, SettingDraft]) -> GatewayConfig:
        try:
            chat_key, embed_key, unreadable = self._key(rows["chat_key"]), self._key(rows["embed_key"]), False
        except DecryptionError:
            chat_key, embed_key, unreadable = "", "", True
        return GatewayConfig(rows["gateway_url"].value, chat_key, embed_key, rows["chat_model"].value,
                             rows["embed_model"].value, int(rows["timeout"].value), keys_unreadable=unreadable)

    async def _check(self, rows: dict[str, SettingDraft]) -> str | None:
        config = self._config(rows)
        if config.keys_unreadable:
            return "model_keys_unreadable"
        return await self._tester(config)
