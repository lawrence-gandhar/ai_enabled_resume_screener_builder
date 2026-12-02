"""Live settings reach the modules, the web app and the worker: a Reload takes effect without a restart."""

import asyncio
from pathlib import Path

import httpx
import pytest
from ai_kit.errors import Rejected
from ai_kit.files import upload_limit_mb
from ai_kit.llm.base import ModelError
from ai_kit.settings import MAX_UPLOAD_MB
from litestar.stores.memory import MemoryStore
from litestar.testing import TestClient
from service_kit.app import build_resources
from service_kit.auth.limiter import MemoryLoginLimiter
from service_kit.db import Base, create_engine_and_sessions
from sqlalchemy import create_engine

from app.config import load_settings
from app.installed import build_modules, refresh_live, run_pinned
from app.main import create_app
from app.module import DashboardSection, Module
from tests.resume_builder.fakes import FakeEmbedder, FakeModel, MemoryVectorStore, RecordingQueue, pdf
from tests.settings.test_service import FakeTester

OLD, NEW = "http://old-gateway:4000", "http://new-gateway:4000"
ENV = {"llm_url": OLD, "llm_chat_key": "sk-chat-env-1111", "llm_embed_key": "sk-embed-env-2222",
       "llm_chat_model": "chat-a", "llm_embed_model": "embed-a", "llm_timeout": 600, "llm_context_size": 8192,
       "max_upload_mb": 5, "max_pages": 20, "interview_max_pages": 200, "portal_url": "http://portal:8001"}
# The Settings page as submitted: the .env values, both key boxes left empty to keep the keys.
FORM = {"gateway_url": OLD, "chat_key": "", "embed_key": "", "chat_model": "chat-a", "embed_model": "embed-a",
        "timeout": "600", "context_size": "8192", "analysis_concurrency": "2", "max_upload_mb": "5", "max_pages": "20",
        "interview_max_pages": "200", "portal_url": "http://portal:8001"}
STUDY_TEXT = "Python is a programming language used for services and data work."
TWO_MB = b"%PDF-" + b"0" * (2 * 1024 * 1024)


def state(installed: list[Module]) -> dict:
    return {name: value for module in installed for name, value in module.state.items()}


async def publish(installed: list[Module], **changes: str) -> int:
    """Save and Reload, as the Admin does on the Settings page."""
    service = state(installed)["settings_service"]
    await service.save("admin", FORM | changes)
    return await service.reload("admin")


@pytest.fixture
def settings(settings_values):
    return load_settings(**(settings_values | ENV))


@pytest.fixture
def run(settings):
    """Run a scenario against modules built as the web app and the worker build them, on a real database."""
    def runner(scenario, **fakes):
        async def main():
            engine, _ = create_engine_and_sessions(settings.database_url.get_secret_value())
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            await engine.dispose()
            resources = build_resources(settings)

            def build() -> list[Module]:
                return build_modules(settings, resources, queue=RecordingQueue(), gateway_tester=FakeTester(),
                                     **fakes)

            try:
                return await scenario(build)
            finally:
                await resources.close()

        return asyncio.run(main())

    return runner


@pytest.fixture
def gateway(monkeypatch):
    """Every request the real gateway client sends, by host; each one is refused so nothing runs further."""
    hosts: list[str] = []

    def refuse(request: httpx.Request) -> httpx.Response:
        hosts.append(request.url.host)
        return httpx.Response(503)

    class Recording(httpx.AsyncClient):
        def __init__(self, **options) -> None:
            super().__init__(**options | {"transport": httpx.MockTransport(refuse)})

    monkeypatch.setattr("ai_kit.llm.gateway.httpx.AsyncClient", Recording)
    return hosts


async def check(status) -> None:
    with pytest.raises(ModelError):
        await status.check()


def test_service_sees_a_new_upload_limit_after_refresh(run):
    async def scenario(build):
        installed = build()
        documents = state(installed)["interviews"].documents
        resumes = state(installed)["resume_builder"].resumes
        await refresh_live(installed)
        await documents.upload("admin", "first.pdf", TWO_MB + b"1")  # 5 MB from .env
        await publish(installed, max_upload_mb="1")
        await documents.upload("admin", "second.pdf", TWO_MB + b"2")  # Reloaded, but not yet read here
        await refresh_live(installed)
        refused = []
        for service, name in ((documents, "third.pdf"), (resumes, "cv.pdf")):
            with pytest.raises(Rejected) as raised:
                await service.upload("admin", name, TWO_MB + b"3")
            refused.append(raised.value.code)
        return refused

    assert run(scenario, embedder=FakeEmbedder(), model=FakeModel(), vectors=MemoryVectorStore(),
               document_vectors=MemoryVectorStore()) == ["too_large", "too_large"]


def test_gateway_client_follows_a_reload(run, gateway):
    async def scenario(build):
        installed = build()
        found = state(installed)
        await refresh_live(installed)
        await check(found["model_status"])
        document = await found["interviews"].documents.upload("admin", "guide.pdf", pdf(STUDY_TEXT))
        await publish(installed, gateway_url=NEW)
        await check(found["model_status"])  # not refreshed yet: still the old address
        await refresh_live(installed)
        await check(found["model_status"])  # the dashboard's check
        await installed_job(installed, "vectorize")(document.id)  # Interview Management's embedder
        return await found["interviews"].documents.get(document.id)

    document = run(scenario)
    assert gateway == ["old-gateway", "old-gateway", "new-gateway", "new-gateway"]
    assert (document.status, document.error_code) == ("failed", "model_unavailable")  # the job met the refusal (a 503): no fake


def installed_job(installed: list[Module], kind: str):
    return next(module.jobs[kind] for module in installed if kind in module.jobs)


def probe_module(jobs: dict) -> Module:
    async def dashboard(request):
        return DashboardSection("Probe", [])

    return Module(name="Probe", navigation=(), audit_actions={}, handlers=[], state={}, dashboard=dashboard,
                  templates=Path("."), jobs=jobs)


def test_a_job_keeps_its_settings_while_a_reload_happens(run, gateway):
    seen: list[tuple[str, int]] = []

    async def scenario(build):
        for item_id in ("first", "second"):
            installed = build()  # the worker builds the modules afresh for each job
            live, status = state(installed)["settings_live"], state(installed)["model_status"]

            async def probe(job: str) -> None:
                seen.append((job, live.current().revision))
                await check(status)
                if job == "first":
                    await publish(installed, gateway_url=NEW, max_pages="30")  # a Reload in the middle
                seen.append((job, live.current().revision))
                await check(status)

            await run_pinned([*installed, probe_module({"probe": probe})], "probe", item_id)

    run(scenario)
    assert seen == [("first", 0), ("first", 0), ("second", 1), ("second", 1)]
    assert gateway == ["old-gateway", "old-gateway", "new-gateway", "new-gateway"]


def test_web_requests_refresh_before_handling(settings, settings_values):
    Base.metadata.create_all(create_engine(settings_values["database_url"].replace("+aiosqlite", "")))
    model = FakeModel()
    app = create_app(settings, stores={"sessions": MemoryStore()}, limiter=MemoryLoginLimiter(),
                     health_checks={"database": _ok, "redis": _ok}, queue=RecordingQueue(), embedder=FakeEmbedder(),
                     model=model, vectors=MemoryVectorStore(), model_status=model,
                     document_vectors=MemoryVectorStore(), gateway_tester=FakeTester())
    with TestClient(app) as client:
        client.get("/login")
        client.post("/login", data={"username": "admin", "password": "correct-horse-battery",
                                    "_csrf_token": client.cookies.get("app_csrftoken")})
        assert "PDF files up to 5 MB each" in client.get("/people").text

        asyncio.run(_reload_elsewhere(settings, max_upload_mb="1"))  # another process, same database
        client.get("/health")
        assert app.state.live.current().revision == 0  # the health check does not read settings

        assert "PDF files up to 1 MB each" in client.get("/people").text
        assert "PDF files up to 1 MB each" in client.get("/interview/documents").text
        assert app.state.live.current().revision == 1


async def _ok() -> None:
    return None


async def _reload_elsewhere(settings, **changes: str) -> None:
    resources = build_resources(settings)
    try:
        await publish(build_modules(settings, resources, queue=RecordingQueue(), gateway_tester=FakeTester(),
                                    embedder=FakeEmbedder(), model=FakeModel()), **changes)
    finally:
        await resources.close()


def test_request_size_cap_is_the_ceiling_not_the_chosen_limit(settings_values):
    app = create_app(load_settings(**(settings_values | ENV | {"max_upload_mb": 1})),
                     stores={"sessions": MemoryStore()}, limiter=MemoryLoginLimiter(), queue=RecordingQueue(),
                     embedder=FakeEmbedder(), model=FakeModel())
    # The chosen limit can rise after a Reload; the web server's cap is fixed at start-up.
    assert app.request_max_body_size == (upload_limit_mb(MAX_UPLOAD_MB) + 1) * 1024 * 1024
    assert MAX_UPLOAD_MB == 100


def answers(schema: str, prompt: str) -> dict:
    return {}  # an empty reading and no verdicts: only the number of parts sent matters here


def test_a_reloaded_context_size_reaches_cv_reading_and_rating(run):
    # 12,600 characters: one part at the .env size (8192 tokens, 16,384 characters), two at 4096 tokens.
    text, model, parts = "Python developer. " * 700, FakeModel(answers), []

    async def sent(read) -> int:
        before = len(model.prompts)
        await read
        return len(model.prompts) - before

    async def parts_of(rate, text) -> int:
        """The parts rating would judge this text in: the subgraph's `judge` workers, one for each."""
        return len(rate._graph._pieces(text))

    async def scenario(build):
        for item_id in ("first", "second"):
            installed = build()  # the worker builds the modules afresh for each job
            services = state(installed)["resume_builder"]

            async def probe(job: str) -> None:
                # The parts CV reading (ingest) and rating would send for this text.
                reading = [sent(services.ingest._extractor.read(text)),
                           parts_of(services.rate, text)]
                parts.append((job, [await count for count in reading]))
                if job == "first":
                    await publish(installed, context_size="4096")  # a Reload in the middle
                    reading = [sent(services.ingest._extractor.read(text)),
                               parts_of(services.rate, text)]
                    parts.append((job, [await count for count in reading]))

            await run_pinned([*installed, probe_module({"probe": probe})], "probe", item_id)

    run(scenario, embedder=FakeEmbedder(), model=model, vectors=MemoryVectorStore(),
        document_vectors=MemoryVectorStore())
    assert parts == [("first", [1, 1]), ("first", [1, 1]), ("second", [2, 2])]
