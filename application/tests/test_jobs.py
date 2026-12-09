import asyncio
from types import SimpleNamespace

import pytest
from service_kit.app import build_resources

from app.config import load_settings
from app.installed import build_modules, job_handlers, run_job
from tests.resume_builder.fakes import RecordingQueue


def module(**jobs):
    return SimpleNamespace(jobs=jobs)


def test_every_existing_job_kind_is_still_handled(settings_values):
    async def kinds():
        settings = load_settings(**settings_values)
        resources = build_resources(settings)
        try:
            return set(job_handlers(build_modules(settings, resources, queue=RecordingQueue())))
        finally:
            await resources.close()

    assert asyncio.run(kinds()) == {"ingest", "rate", "cv", "vectorize", "questions", "batch", "batch_retry", "academy.import"}


def test_two_modules_cannot_claim_one_kind():
    async def handler(_):
        pass

    with pytest.raises(ValueError, match="ingest"):
        job_handlers([module(ingest=handler), module(ingest=handler)])


def test_a_known_kind_runs_and_an_unknown_one_is_dropped(caplog):
    ran = []

    async def handler(item_id):
        ran.append(item_id)

    asyncio.run(run_job({"ingest": handler}, "ingest", "7"))
    asyncio.run(run_job({"ingest": handler}, "gone", "8"))
    assert ran == ["7"] and "Unknown job" in caplog.text
