"""The background worker: runs one queued job at a time."""

import asyncio

from service_kit.app import build_resources

from app.celery_app import create_celery_app
from app.config import load_settings
from app.modules.resume_builder.container import build_services
from app.modules.resume_builder.jobs import TASK_NAME, CeleryQueue

settings = load_settings()
celery_app = create_celery_app(settings)


async def _run(kind: str, item_id: str) -> None:
    # Fresh connections for every job: each job has its own event loop.
    resources = build_resources(settings)
    try:
        services = build_services(settings, resources.sessions, resources.audit, queue=CeleryQueue(celery_app))
        await services.run_job(kind, item_id)
    finally:
        await resources.close()


@celery_app.task(name=TASK_NAME)
def run_job(kind: str, item_id: str) -> None:
    asyncio.run(_run(kind, item_id))
