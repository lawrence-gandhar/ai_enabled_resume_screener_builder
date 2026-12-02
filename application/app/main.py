"""Application factory: one web application made of modules."""

from pathlib import Path

from ai_kit.files import upload_limit_mb
from ai_kit.jobs import CeleryQueue, JobQueue
from ai_kit.llm.base import Embedder, LanguageModel, ModelStatus
from ai_kit.vectors import VectorStore
from litestar import Litestar
from service_kit.app import build_resources, create_web_app
from service_kit.auth.limiter import LoginLimiter
from service_kit.auth.service import EnvAdminAuthenticator
from service_kit.logs import configure_logging

from app.celery_app import create_celery_app
from app.config import Settings, load_settings
from app.dashboard import dashboard
from app.installed import build_modules, job_handlers
from app.modules.data_management.connections.adapters.base import DatabaseAdapter
from app.modules.data_management.connections.target import Resolver, system_resolver
from app.modules.settings.service import Tester
from app.product import product

APP_DIR = Path(__file__).parent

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
) -> Litestar:
    resources = build_resources(settings)
    installed = build_modules(
        settings, resources, queue=queue or CeleryQueue(create_celery_app(settings)), adapters=adapters,
        resolve=resolve, embedder=embedder, model=model, vectors=vectors, model_status=model_status,
        document_vectors=document_vectors, gateway_tester=gateway_tester)
    job_handlers(installed)  # a job kind claimed twice stops start-up
    state: dict = {"modules": installed, "settings": settings}
    for module in installed:
        state |= module.state
    return create_web_app(
        settings, resources, product(installed),
        authenticator=EnvAdminAuthenticator(settings.admin_username, settings.admin_password.get_secret_value()),
        template_dirs=[APP_DIR / "templates", *(module.templates for module in installed)],
        vendor_dir=APP_DIR / "vendor",
        handlers=[dashboard, *(handler for module in installed for handler in module.handlers)],
        state=state, stores=stores, limiter=limiter, health_checks=health_checks,
        max_body_size=(upload_limit_mb(settings.max_upload_mb) + 1) * 1024 * 1024,
    )


def build() -> Litestar:
    """Entry point for the web server."""
    configure_logging()
    return create_app(load_settings())
