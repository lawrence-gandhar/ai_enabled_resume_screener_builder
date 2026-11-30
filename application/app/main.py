"""Application factory: one web application made of modules."""

from pathlib import Path

from litestar import Litestar
from service_kit.app import build_resources, create_web_app
from service_kit.auth.limiter import LoginLimiter
from service_kit.logs import configure_logging

from app import modules
from app.celery_app import create_celery_app
from app.config import Settings, load_settings
from app.dashboard import dashboard
from app.modules.data_management.connections.adapters.base import DatabaseAdapter
from app.modules.data_management.connections.target import Resolver, system_resolver
from app.modules.resume_builder.jobs import CeleryQueue, JobQueue
from app.modules.resume_builder.llm.base import Embedder, LanguageModel, ModelStatus
from app.modules.resume_builder.resumes.vectors import VectorStore
from app.product import product

APP_DIR = Path(__file__).parent
FILES_PER_UPLOAD = 20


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
) -> Litestar:
    resources = build_resources(settings)
    # A new module is added to this list; the menu, dashboard and audit names follow from it.
    installed = [
        modules.data_management.build(settings, resources, adapters=adapters, resolve=resolve),
        modules.resume_builder.build(
            settings, resources, queue=queue or CeleryQueue(create_celery_app(settings)), embedder=embedder,
            model=model, vectors=vectors, model_status=model_status),
    ]
    state: dict = {"modules": installed, "settings": settings}
    for module in installed:
        state |= module.state
    return create_web_app(
        settings, resources, product(installed),
        template_dirs=[APP_DIR / "templates", *(module.templates for module in installed)],
        vendor_dir=APP_DIR / "vendor",
        handlers=[dashboard, *(handler for module in installed for handler in module.handlers)],
        state=state, stores=stores, limiter=limiter, health_checks=health_checks,
        max_body_size=(settings.max_upload_mb * FILES_PER_UPLOAD + 1) * 1024 * 1024,
    )


def build() -> Litestar:
    """Entry point for the web server."""
    configure_logging()
    return create_app(load_settings())
