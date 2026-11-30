"""Application factory: the one place implementations are chosen and wired together."""

import base64
from pathlib import Path

from litestar import Litestar
from litestar.config.csrf import CSRFConfig
from litestar.plugins.jinja import JinjaTemplateEngine
from litestar.datastructures import ResponseHeader, State
from litestar.exceptions import NotFoundException
from litestar.static_files import create_static_files_router
from litestar.stores.redis import RedisStore
from litestar.template import TemplateConfig
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.engine import make_url

from app.audit.controller import audit_log
from app.audit.repository import SqlAuditRepository
from app.audit.service import AuditService
from app.auth.controller import log_in, log_out, show_login
from app.auth.guards import LoginRequired, redirect_to_login
from app.auth.limiter import LoginLimiter, RedisLoginLimiter
from app.auth.service import EnvAdminAuthenticator
from app.auth.session import RotatingSessionConfig
from app.config import Settings, load_settings
from app.connections.adapters.base import DatabaseAdapter
from app.connections.adapters.postgresql import PostgresAdapter
from app.connections.controller import ConnectionController
from app.connections.repository import SqlConnectionRepository
from app.connections.service import ConnectionService
from app.connections.target import Resolver, TargetGuard, system_resolver
from app.dashboard import dashboard
from app.db import create_engine_and_sessions
from app.errors import exception_handlers
from app.health import health
from app.logs import RequestIdMiddleware, configure_logging
from app.security.crypto import AesGcmCipher
from app.security.permissions import AdminOnlyChecker
from ui_kit import COMPONENT_DIR, TEMPLATE_DIR, TOKEN_DIR, component_stylesheets

APP_DIR = Path(__file__).parent
SESSION_SECONDS = 8 * 60 * 60
SECURITY_HEADERS = {
    "content-security-policy": "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; form-action 'self'",
    "x-content-type-options": "nosniff",
    "referrer-policy": "same-origin",
}


def _only_assets(request) -> None:
    """Static folders also hold templates; those are never served."""
    if request.url.path.endswith(".html"):
        raise NotFoundException()


def _static_routes() -> list:
    folders = {"/static/components": COMPONENT_DIR, "/static/tokens": TOKEN_DIR, "/static/vendor": APP_DIR / "vendor"}
    return [
        create_static_files_router(
            path=path, directories=[folder], name=path.rsplit("/", 1)[-1],
            before_request=_only_assets, opt={"skip_session": True},
        )
        for path, folder in folders.items()
    ]


def create_app(
    settings: Settings,
    *,
    stores: dict | None = None,
    limiter: LoginLimiter | None = None,
    health_checks: dict | None = None,
    adapters: dict[str, DatabaseAdapter] | None = None,
    resolve: Resolver = system_resolver,
) -> Litestar:
    engine, sessions = create_engine_and_sessions(settings.database_url.get_secret_value())
    redis = Redis.from_url(settings.redis_url.get_secret_value())

    async def check_database() -> None:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    async def check_redis() -> None:
        await redis.ping()

    async def close() -> None:
        await engine.dispose()
        await redis.aclose()

    session_config = RotatingSessionConfig(max_age=SESSION_SECONDS, secure=settings.cookie_secure, samesite="lax")
    audit = AuditService(SqlAuditRepository(sessions))
    own_database = make_url(settings.database_url.get_secret_value())
    allowed = [host.strip() for host in settings.allowed_db_hosts.split(",") if host.strip()]
    key_id = settings.encryption_key_id
    connections = ConnectionService(
        SqlConnectionRepository(sessions),
        AesGcmCipher({key_id: base64.b64decode(settings.encryption_key.get_secret_value())}, key_id),
        adapters or {"postgresql": PostgresAdapter(settings.db_connect_timeout)},
        audit,
        TargetGuard(own_database.host, own_database.port or 5432, allowed, resolve),
    )
    state = State({
        "connections": connections,
        "authenticator": EnvAdminAuthenticator(settings.admin_username, settings.admin_password.get_secret_value()),
        "permissions": AdminOnlyChecker(),
        "limiter": limiter or RedisLoginLimiter(redis),
        "audit": audit,
        "session_config": session_config,
        "health_checks": health_checks if health_checks is not None
        else {"database": check_database, "redis": check_redis},
    })
    return Litestar(
        route_handlers=[show_login, log_in, log_out, dashboard, ConnectionController, audit_log, health,
                        *_static_routes()],
        state=state,
        stores=stores or {"sessions": RedisStore(redis, namespace="sessions", handle_client_shutdown=False)},
        middleware=[RequestIdMiddleware(), session_config.middleware],
        csrf_config=CSRFConfig(
            secret=settings.secret_key.get_secret_value(),
            cookie_secure=settings.cookie_secure,
            cookie_httponly=True,
        ),
        template_config=TemplateConfig(
            directory=[APP_DIR / "templates", TEMPLATE_DIR],
            engine=JinjaTemplateEngine,
            engine_callback=lambda e: e.engine.globals.update(component_stylesheets=component_stylesheets),
        ),
        response_headers=[ResponseHeader(name=k, value=v) for k, v in SECURITY_HEADERS.items()]
        + [ResponseHeader(name="cache-control", value="no-store")],
        exception_handlers={**exception_handlers, LoginRequired: redirect_to_login},
        on_shutdown=[close],
        logging_config=None,
        openapi_config=None,
    )


def build() -> Litestar:
    """Entry point for the web server."""
    configure_logging()
    return create_app(load_settings())
