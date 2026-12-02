"""The background worker: runs one queued job at a time."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from ai_kit.jobs import TASK_NAME, CeleryQueue
from service_kit.app import build_resources

from app.celery_app import create_celery_app
from app.config import load_settings
from app.installed import build_modules, job_handlers, run_pinned
from app.module import Module

settings = load_settings()
celery_app = create_celery_app(settings)


@asynccontextmanager
async def _installed() -> AsyncIterator[list[Module]]:
    # Fresh connections each time: every job has its own event loop.
    resources = build_resources(settings)
    try:
        yield build_modules(settings, resources, queue=CeleryQueue(celery_app))
    finally:
        await resources.close()


async def _check() -> None:
    async with _installed() as installed:
        job_handlers(installed)


async def _run(kind: str, item_id: str) -> None:
    async with _installed() as installed:
        await run_pinned(installed, kind, item_id)  # reads the settings once: a Reload reaches the next job


asyncio.run(_check())  # a job kind claimed twice stops start-up, before any job is taken


@celery_app.task(name=TASK_NAME)
def deliver(kind: str, item_id: str) -> None:
    asyncio.run(_run(kind, item_id))
