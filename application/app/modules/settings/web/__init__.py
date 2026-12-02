"""What the module's web handlers share."""

from litestar import Request

from app.modules.settings.live import SnapshotLive
from app.modules.settings.service import SettingsService


def service(request: Request) -> SettingsService:
    return request.app.state.settings_service


def live(request: Request) -> SnapshotLive:
    return request.app.state.settings_live
