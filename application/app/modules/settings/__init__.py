"""Settings: the gateway, file limits and portal link an admin can change.

The application uses `build` and, for the gateway check it lets tests replace, the `service.Tester` type."""

import base64
from pathlib import Path
from typing import Protocol

from ai_kit.llm.base import ModelError
from ai_kit.llm.gateway import GatewayClient
from ai_kit.llm.live import GatewayConfig
from litestar import Request
from pydantic import SecretStr
from service_kit.app import Resources
from service_kit.crypto import AesGcmCipher
from ui_kit import Tile

from app.module import DashboardSection, Module
from app.modules.settings.live import SnapshotLive
from app.modules.settings.repository import SettingsRepository
from app.modules.settings.service import SettingsService, Tester
from app.modules.settings.web.settings import SettingsController


class AppSettings(Protocol):
    """What this module reads from the application's settings: the .env values it starts from."""

    llm_url: str
    llm_chat_key: SecretStr
    llm_embed_key: SecretStr
    llm_chat_model: str
    llm_embed_model: str
    llm_timeout: int
    llm_context_size: int
    analysis_concurrency: int
    max_upload_mb: int
    max_pages: int
    interview_max_pages: int
    portal_url: str
    encryption_key: SecretStr
    encryption_key_id: str


def env_defaults(settings: AppSettings) -> dict[str, str]:
    """Every field's .env value as text, keys in plain: the first draft, and what applies before a Reload."""
    return {
        "gateway_url": settings.llm_url, "chat_key": settings.llm_chat_key.get_secret_value(),
        "embed_key": settings.llm_embed_key.get_secret_value(), "chat_model": settings.llm_chat_model,
        "embed_model": settings.llm_embed_model, "timeout": str(settings.llm_timeout),
        "context_size": str(settings.llm_context_size),
        "analysis_concurrency": str(settings.analysis_concurrency), "max_upload_mb": str(settings.max_upload_mb),
        "max_pages": str(settings.max_pages), "interview_max_pages": str(settings.interview_max_pages),
        "portal_url": settings.portal_url,
    }


async def check_gateway(config: GatewayConfig) -> str | None:
    """Ask the gateway for both models; the error code, or None when they answer."""
    if config.keys_unreadable:
        return "model_keys_unreadable"
    client = GatewayClient(config.url, config.chat_key, config.embed_key, config.chat_model, config.embed_model,
                           config.timeout)
    try:
        await client.check()
    except ModelError as error:
        return error.code
    return None


async def _dashboard(request: Request) -> DashboardSection:
    status = await request.app.state.settings_service.status()
    revision = f"Revision {status.live_revision}" if status.live_revision else "From .env"
    tiles = [Tile("Live settings", revision, "la-cog")]
    if status.pending:
        tiles.append(Tile("Changes waiting", "Not reloaded", "la-exclamation-triangle", "warning"))
    return DashboardSection("Settings", tiles)


def build(settings: AppSettings, resources: Resources, *, tester: Tester | None = None) -> Module:
    key_id = settings.encryption_key_id
    cipher = AesGcmCipher({key_id: base64.b64decode(settings.encryption_key.get_secret_value())}, key_id)
    repository, defaults = SettingsRepository(resources.sessions), env_defaults(settings)
    service = SettingsService(repository, cipher, resources.audit, defaults, tester or check_gateway)
    live = SnapshotLive(repository, cipher, defaults)
    return Module(
        name="Settings",
        navigation=(("Settings", "/settings", "la-cog"),),
        audit_actions={"settings.save": "Saved settings", "settings.test": "Tested the AI gateway",
                       "settings.reload": "Reloaded settings"},
        handlers=[SettingsController],
        state={"settings_service": service, "settings_live": live},
        dashboard=_dashboard,
        templates=Path(__file__).parent / "templates",
        live=live,
    )
