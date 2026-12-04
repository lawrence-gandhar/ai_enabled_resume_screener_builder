"""Application factory: one web application made of modules."""

import logging
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path

from ai_kit.files import upload_limit_mb
from ai_kit.jobs import CeleryQueue, JobQueue
from ai_kit.llm.base import Embedder, LanguageModel, ModelStatus
from ai_kit.settings import MAX_UPLOAD_MB
from ai_kit.vectors import VectorStore
from litestar import Litestar, Request
from service_kit.app import build_resources, create_web_app
from service_kit.auth.limiter import LoginLimiter
from service_kit.auth.service import EnvAdminAuthenticator
from service_kit.logs import configure_logging

from app.celery_app import create_celery_app
from app.config import Settings, load_settings
from app.dashboard import dashboard
from app.auth import StaffAdminAuthenticator, staff_checker
from app.installed import build_modules, exam_gateway, job_handlers, live_settings, refresh_live
from app.module import Module
from app.modules.data_management.connections.adapters.base import DatabaseAdapter
from app.modules.data_management.connections.target import Resolver, system_resolver
from app.modules.settings.service import Tester
from app.product import product

APP_DIR = Path(__file__).parent
# Fixed at start-up, so sized for the largest file anyone may choose; the chosen limit is checked per upload.
MAX_BODY = (upload_limit_mb(MAX_UPLOAD_MB) + 1) * 1024 * 1024
logger = logging.getLogger(__name__)
NO_SETTINGS_PREFIX, NO_SETTINGS_PATH = "/static/", "/health"  # requests that read no settings


def _reads_settings(path: str) -> bool:
    return path != NO_SETTINGS_PATH and not path.startswith(NO_SETTINGS_PREFIX)


def create_app(
    settings: Settings,
    *,
    stores: dict | None = None,
    limiter: LoginLimiter | None = None,
    health_checks: dict | None = None,
    adapters: dict[str, DatabaseAdapter] | None = None,
    resolve: Resolver = system_resolver,
    queue: JobQueue | None = None,
    embedder: Embedder | None = None,
    model: LanguageModel | None = None,
    vectors: VectorStore | None = None,
    model_status: ModelStatus | None = None,
    document_vectors: VectorStore | None = None,
    gateway_tester: Tester | None = None,
    saver: Callable[[], AbstractAsyncContextManager] | None = None,
) -> Litestar:
    resources = build_resources(settings)
    installed = build_modules(
        settings, resources, queue=queue or CeleryQueue(create_celery_app(settings)), adapters=adapters,
        resolve=resolve, embedder=embedder, model=model, vectors=vectors, model_status=model_status,
        document_vectors=document_vectors, gateway_tester=gateway_tester, saver=saver)
    job_handlers(installed)  # a job kind claimed twice stops start-up
    state: dict = {"modules": installed, "settings": settings, "live": live_settings(installed)}
    for module in installed:
        state |= module.state
    admin = EnvAdminAuthenticator(settings.admin_username, settings.admin_password.get_secret_value())
    exams = exam_gateway(installed)
    return create_web_app(
        settings, resources, product(installed),
        authenticator=StaffAdminAuthenticator(admin, exams.staff_authenticator()) if exams else admin,
        permissions=staff_checker() if exams else None,
        template_dirs=[APP_DIR / "templates", *(module.templates for module in installed)],
        vendor_dir=APP_DIR / "vendor",
        handlers=[dashboard, *(handler for module in installed for handler in module.handlers)],
        state=state, stores=stores, limiter=limiter, health_checks=health_checks, max_body_size=MAX_BODY,
        before_request=_refreshing(installed),
    )


def _refreshing(installed: list[Module]) -> Callable[[Request], Awaitable[None]]:
    async def refresh(request: Request) -> None:
        """Each request sees the latest Reload: one small query when nothing changed."""
        if not _reads_settings(request.url.path):
            return
        try:
            await refresh_live(installed)
        except Exception as error:
            # Keep the last good values so pages and login still work. Log the kind only: the message
            # of a bad stored value could carry the value itself.
            logger.error("Could not refresh the settings; keeping the last good values",
                         extra={"context": {"error": type(error).__name__}})

    return refresh


def build() -> Litestar:
    """Entry point for the web server."""
    configure_logging()
    return create_app(load_settings())
