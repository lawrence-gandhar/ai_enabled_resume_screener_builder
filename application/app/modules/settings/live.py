"""The settings in force while the application runs: the latest snapshot, or .env until one exists."""

from typing import TypeVar

from ai_kit.llm.live import GatewayConfig
from service_kit.crypto import DecryptionError, Sealed, SecretCipher

from app.module import LiveValues
from app.modules.settings.repository import SettingsRepository
from app.modules.settings.service import setting_context

T = TypeVar("T")


class LiveView:
    """The base settings with the changeable values read live; everything else comes from the base."""

    def __init__(self, live: "SnapshotLive", base: object) -> None:
        self._live, self._base = live, base

    def __getattr__(self, name: str):
        if name.startswith("_"):  # not set up yet, as during copy or pickle: never look it up live
            raise AttributeError(name)
        values = self._live.current()
        mapping = {"max_upload_mb": values.max_upload_mb, "max_pages": values.max_pages,
                   "interview_max_pages": values.interview_max_pages, "portal_url": values.portal_url,
                   "llm_context_size": values.context_size, "text_limit": values.context_size * 2,
                   "analysis_concurrency": values.analysis_concurrency}
        return mapping[name] if name in mapping else getattr(self._base, name)


class SnapshotLive:
    def __init__(self, repository: SettingsRepository, cipher: SecretCipher, defaults: dict[str, str]) -> None:
        self._repository, self._cipher, self._defaults = repository, cipher, defaults
        self._values = self._build(0, {name: {"value": value} for name, value in defaults.items()})

    def current(self) -> LiveValues:
        return self._values

    async def refresh(self) -> None:
        if await self._repository.latest_revision() == self._values.revision:
            return
        snapshot = await self._repository.latest_snapshot()
        # A slower request may arrive with an older snapshot after a newer one was applied: never go back.
        if snapshot is not None and snapshot.revision > self._values.revision:
            self._values = self._build(snapshot.revision, snapshot.values)

    def view(self, base: T) -> T:
        return LiveView(self, base)  # type: ignore[return-value]

    def _build(self, revision: int, stored: dict[str, dict]) -> LiveValues:
        def value(name: str) -> str:
            # A field added after this snapshot was taken has the .env default.
            return stored[name]["value"] if name in stored else self._defaults[name]

        try:
            chat_key, embed_key, unreadable = self._key(stored, "chat_key"), self._key(stored, "embed_key"), False
        except DecryptionError:
            chat_key, embed_key, unreadable = "", "", True  # never fall back to the .env keys
        gateway = GatewayConfig(value("gateway_url"), chat_key, embed_key, value("chat_model"),
                                value("embed_model"), int(value("timeout")), keys_unreadable=unreadable)
        return LiveValues(revision, gateway, int(value("context_size")),
                          int(value("analysis_concurrency")), int(value("max_upload_mb")),
                          int(value("max_pages")), int(value("interview_max_pages")), value("portal_url"))

    def _key(self, stored: dict[str, dict], name: str) -> str:
        if name not in stored:  # a key field the snapshot lacks: no key
            return ""
        entry = stored[name]
        if "value" in entry:  # the .env default, in plain text
            return entry["value"]
        if not entry["token"]:
            return ""
        return self._cipher.decrypt(Sealed(entry["token"], entry["key_id"]), context=setting_context(name))
