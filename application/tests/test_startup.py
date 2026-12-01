"""A job kind claimed twice stops the web application and the worker before they take work."""

import importlib
import sys
from dataclasses import replace

import pytest
from litestar.stores.memory import MemoryStore

import app.installed
import app.main
from app.config import load_settings
from tests.resume_builder.fakes import RecordingQueue


@pytest.fixture
def clashing_modules(monkeypatch):
    """The real modules, with a second one claiming Resume Builder's `ingest`."""
    real = app.installed.build_modules

    async def handler(_):
        pass

    def build(*args, **kwargs):
        first, *others = real(*args, **kwargs)
        return [replace(first, jobs={"ingest": handler}), *others]

    monkeypatch.setattr(app.installed, "build_modules", build)
    monkeypatch.setattr(app.main, "build_modules", build)


def test_the_web_application_does_not_start(settings_values, clashing_modules):
    with pytest.raises(ValueError, match="ingest"):
        app.main.create_app(load_settings(**settings_values), stores={"sessions": MemoryStore()},
                            queue=RecordingQueue())


@pytest.fixture
def worker_environment(settings_values, monkeypatch):
    for name, value in settings_values.items():
        monkeypatch.setenv(name.upper(), str(value))
    monkeypatch.delitem(sys.modules, "app.worker", raising=False)
    yield
    sys.modules.pop("app.worker", None)


def test_the_worker_does_not_start(worker_environment, clashing_modules):
    with pytest.raises(ValueError, match="ingest"):
        importlib.import_module("app.worker")


def test_the_worker_starts_and_listens_for_the_unchanged_task_name(worker_environment):
    worker = importlib.import_module("app.worker")
    assert "jobs.run" in worker.celery_app.tasks
