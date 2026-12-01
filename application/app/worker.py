"""The background worker: runs one queued job at a time."""

import asyncio

from ai_kit.jobs import TASK_NAME, CeleryQueue
from service_kit.app import build_resources

from app.celery_app import create_celery_app
from app.config import load_settings
from app.installed import build_modules, job_handlers, run_job

settings = load_settings()
celery_app = create_celery_app(settings)


async def _run(kind: str, item_id: str) -> None:
    # Fresh connections for every job: each job has its own event loop.
    resources = build_resources(settings)
    try:
        installed = build_modules(settings, resources, queue=CeleryQueue(celery_app))
        await run_job(job_handlers(installed), kind, item_id)
    finally:
        await resources.close()


@celery_app.task(name=TASK_NAME)
def deliver(kind: str, item_id: str) -> None:
    asyncio.run(_run(kind, item_id))
