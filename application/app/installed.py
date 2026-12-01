"""The installed modules: built here for both the web application and the worker."""

import logging

from ai_kit.jobs import JobQueue
from ai_kit.llm.base import Embedder, LanguageModel, ModelStatus
from service_kit.app import Resources

from app import modules
from app.config import Settings
from app.module import JobHandler, Module
from app.modules.data_management.connections.adapters.base import DatabaseAdapter
from app.modules.data_management.connections.target import Resolver, system_resolver
from app.modules.resume_builder.resumes.vectors import VectorStore

logger = logging.getLogger(__name__)


def build_modules(
    settings: Settings,
    resources: Resources,
    *,
    queue: JobQueue,
    adapters: dict[str, DatabaseAdapter] | None = None,
    resolve: Resolver = system_resolver,
    embedder: Embedder | None = None,
    model: LanguageModel | None = None,
    vectors: VectorStore | None = None,
    model_status: ModelStatus | None = None,
) -> list[Module]:
    # A new module is added to this list; the menu, dashboard, audit names and jobs follow from it.
    return [
        modules.data_management.build(settings, resources, adapters=adapters, resolve=resolve),
        modules.resume_builder.build(settings, resources, queue=queue, embedder=embedder, model=model,
                                     vectors=vectors, model_status=model_status),
    ]


def job_handlers(installed: list[Module]) -> dict[str, JobHandler]:
    """Every module's job handlers by kind. A kind belongs to one module only."""
    handlers: dict[str, JobHandler] = {}
    for module in installed:
        if claimed := handlers.keys() & module.jobs.keys():
            raise ValueError(f"Job kind claimed twice: {', '.join(sorted(claimed))}")
        handlers |= module.jobs
    return handlers


async def run_job(handlers: dict[str, JobHandler], kind: str, item_id: str) -> None:
    handler = handlers.get(kind)
    if handler is None:
        logger.error("Unknown job kind", extra={"context": {"kind": kind}})
        return
    await handler(item_id)
