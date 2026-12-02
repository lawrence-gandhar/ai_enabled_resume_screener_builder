"""The system as a whole: one sign-in, one menu, one dashboard, separate modules."""

import ast
from pathlib import Path

import pytest
from litestar.stores.memory import MemoryStore
from litestar.testing import TestClient
from service_kit.auth.limiter import MemoryLoginLimiter
from service_kit.db import Base
from sqlalchemy import create_engine

from app.config import load_settings
from app.main import create_app
from tests.data_management.fakes import FakeAdapter, resolve
from tests.resume_builder.fakes import FakeEmbedder, FakeModel, MemoryVectorStore, RecordingQueue

MODULES = Path(__file__).parent.parent / "app" / "modules"


@pytest.fixture
def client(settings_values):
    Base.metadata.create_all(create_engine(settings_values["database_url"].replace("+aiosqlite", "")))

    async def ok() -> None:
        return None

    model = FakeModel()
    # The Settings page shows the portal address; keep it apart from the old per-service localhost links.
    settings = load_settings(**settings_values, portal_url="http://portal.example:8001")
    app = create_app(settings, stores={"sessions": MemoryStore()}, limiter=MemoryLoginLimiter(),
                     health_checks={"database": ok, "redis": ok}, adapters={"postgresql": FakeAdapter()},
                     resolve=resolve, queue=RecordingQueue(), embedder=FakeEmbedder(), model=model,
                     vectors=MemoryVectorStore(), model_status=model,
                     document_vectors=MemoryVectorStore())
    with TestClient(app) as test_client:
        test_client.get("/login")
        test_client.post("/login", data={"username": "admin", "password": "correct-horse-battery",
                                         "_csrf_token": test_client.cookies.get("app_csrftoken")})
        yield test_client


@pytest.mark.parametrize("path", ["/", "/settings", "/connections", "/people", "/requirements", "/interview/documents",
                                  "/audit"])
def test_one_sign_in_and_one_menu_reach_every_module(client, path):
    page = client.get(path)
    assert page.status_code == 200
    for link in ('href="/"', 'href="/settings"', 'href="/connections"', 'href="/people"', 'href="/requirements"',
                 'href="/interview/documents"', 'href="/audit"'):
        assert link in page.text
    for heading in ("Settings", "Data Management", "Resume Builder", "Interview Management", "Administration"):
        assert f">{heading}<" in page.text
    assert "Resume Screener" in page.text and "localhost:" not in page.text


def test_dashboard_shows_every_module_and_service(client):
    page = client.get("/").text
    for text in ("Connections", "People", "Requirements", "AI gateway", "Application database", "Job queue"):
        assert text in page


def _imports(path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
        elif isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
    return found


NAMES = ("settings", "data_management", "resume_builder", "interview_management")


@pytest.mark.parametrize(("module", "other"), [(one, two) for one in NAMES for two in NAMES if one != two])
def test_modules_do_not_import_each_other_or_the_application(module, other):
    for path in (MODULES / module).rglob("*.py"):
        for name in _imports(path):
            parts = name.split(".")
            # By package, not by text: "settings" is also the name of each module's own settings file.
            assert parts[:3] != ["app", "modules", other], (path, name)
            if parts[0] == "app":
                assert name == "app.module" or parts[:3] == ["app", "modules", module], (path, name)
