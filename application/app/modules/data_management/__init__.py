"""Data Management: database connections. The application uses only `build`."""

import base64
from pathlib import Path

from litestar import Request
from service_kit.app import Resources
from sqlalchemy.engine import make_url
from ui_kit import Tile

from app.module import DashboardSection, Module, Panel
from app.modules.data_management.connections.adapters.base import DatabaseAdapter
from app.modules.data_management.connections.adapters.postgresql import PostgresAdapter
from app.modules.data_management.connections.controller import ConnectionController
from app.modules.data_management.connections.presenter import attention_table
from app.modules.data_management.connections.repository import SqlConnectionRepository
from app.modules.data_management.connections.service import ConnectionService
from app.modules.data_management.connections.target import Resolver, TargetGuard, system_resolver
from app.modules.data_management.security.crypto import AesGcmCipher
from app.modules.data_management.settings import DataManagementSettings


async def _dashboard(request: Request) -> DashboardSection:
    views = await request.app.state.connections.list()
    healthy = sum(v.usable for v in views)
    failing = [v for v in views if v.enabled and v.status == "failed"]
    untested = sum(v.enabled and v.status == "untested" for v in views)
    tiles = [
        Tile("Connections", str(len(views)), "la-plug"),
        Tile("Healthy", str(healthy), "la-check-circle", "success" if healthy else "neutral"),
        Tile("Failing", str(len(failing)), "la-exclamation-triangle", "danger" if failing else "neutral"),
        Tile("Not tested", str(untested), "la-clock"),
    ]
    panels = [Panel("Connections that need attention", attention_table(failing), "View all connections",
                    "/connections")] if failing else []
    return DashboardSection("Data Management", tiles, panels)


def build(
    settings: DataManagementSettings,
    resources: Resources,
    *,
    adapters: dict[str, DatabaseAdapter] | None = None,
    resolve: Resolver = system_resolver,
) -> Module:
    own_database = make_url(settings.database_url.get_secret_value())
    allowed = [host.strip() for host in settings.allowed_db_hosts.split(",") if host.strip()]
    key_id = settings.encryption_key_id
    connections = ConnectionService(
        SqlConnectionRepository(resources.sessions),
        AesGcmCipher({key_id: base64.b64decode(settings.encryption_key.get_secret_value())}, key_id),
        adapters or {"postgresql": PostgresAdapter(settings.db_connect_timeout)},
        resources.audit,
        TargetGuard(own_database.host, own_database.port or 5432, allowed, resolve),
    )
    return Module(
        name="Data Management",
        navigation=(("Connections", "/connections", "la-plug"),),
        audit_actions={
            "connection.create": "Added connection", "connection.update": "Changed connection",
            "connection.delete": "Deleted connection", "connection.test": "Tested connection",
            "connection.test_unsaved": "Tested new settings", "connection.enable": "Enabled connection",
            "connection.disable": "Disabled connection",
        },
        handlers=[ConnectionController],
        state={"connections": connections},
        dashboard=_dashboard,
        templates=Path(__file__).parent / "templates",
    )
