"""The installed modules: built here for both the web application and the worker."""

import logging
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

from ai_kit.jobs import JobQueue
from ai_kit.llm.base import Embedder, LanguageModel, ModelStatus
from ai_kit.vectors import VectorStore
from service_kit.app import Resources

from app import modules
from app.config import Settings
from app.module import ExamGateway, JobHandler, LiveSettings, Module
from app.modules.data_management.connections.adapters.base import DatabaseAdapter
from app.modules.data_management.connections.target import Resolver, system_resolver
from app.modules.settings.service import Tester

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
    document_vectors: VectorStore | None = None,
    gateway_tester: Tester | None = None,
    saver: Callable[[], AbstractAsyncContextManager] | None = None,
) -> list[Module]:
    # Settings comes first: the others read its live values.
    settings_module = modules.settings.build(settings, resources, tester=gateway_tester)
    live = settings_module.live
    resume = modules.resume_builder.build(settings, resources, queue=queue, embedder=embedder, model=model,
                                          vectors=vectors, model_status=model_status, live=live, saver=saver)
    interviews = modules.interview_management.build(
        settings, resources, requirements=resume.requirements, queue=queue, embedder=embedder, model=model,
        vectors=document_vectors, live=live, people=resume.people)
    academy = modules.academy.build(settings, resources, exams=interviews.exams, queue=queue, model=model, live=live)
    # A new module is added to this list; the menu, dashboard, audit names and jobs follow from it.
    return [
        settings_module,
        modules.data_management.build(settings, resources, adapters=adapters, resolve=resolve),
        resume,
        interviews,
        # Academy before Staff Learning: their Admin items share one dropdown, Academy's items first
        academy,
        modules.staff_learning.build(settings, resources, exams=interviews.exams, requirements=resume.requirements,
                                     learning=modules.academy.report(academy)),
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


def live_settings(installed: list[Module]) -> LiveSettings:
    """The settings read live, from the one module that owns them."""
    (live,) = [module.live for module in installed if module.live is not None]
    return live


def exam_gateway(installed: list[Module]) -> ExamGateway | None:
    """The exam flow, from the module that owns the exams; None when no installed module does."""
    return next((module.exams for module in installed if module.exams is not None), None)


async def refresh_live(installed: list[Module]) -> None:
    await live_settings(installed).refresh()


async def run_pinned(installed: list[Module], kind: str, item_id: str) -> None:
    """Run one job with the settings in force when it starts.

    The live settings are refreshed here, once, before the job runs, and nothing refreshes them while it
    runs. The modules read the live values when they use them (limits, page counts, prompt sizes, the
    gateway), so every read in the job sees this refresh: a Reload made meanwhile reaches the next job."""
    await refresh_live(installed)
    await run_job(job_handlers(installed), kind, item_id)
