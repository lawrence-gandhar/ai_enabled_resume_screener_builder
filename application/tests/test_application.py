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


def _package(path: Path) -> str:
    """The dotted package a file's relative imports start from."""
    parts = path.relative_to(MODULES.parent.parent).with_suffix("").parts
    return ".".join(parts[:-1])


def _imports(source: str, package: str) -> set[str]:
    """Every module a source imports, relative imports resolved against its package."""
    found = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            anchor = package.split(".")[:len(package.split(".")) - node.level + 1] if node.level else []
            if node.module:
                found.add(".".join([*anchor, node.module]))
            else:  # "from .. import other": the module is among the imported names
                found.update(".".join([*anchor, alias.name]) for alias in node.names)
    return found


def _breaches(module: str, other: str, names: set[str]) -> list[str]:
    """Imports that reach another module, or the application beyond the module contract."""
    breaches = []
    for name in sorted(names):
        parts = name.split(".")
        # By package, not by text: "settings" is also the name of each module's own settings file.
        if parts[:3] == ["app", "modules", other] or (
                parts[0] == "app" and name != "app.module" and parts[:3] != ["app", "modules", module]):
            breaches.append(name)
    return breaches


NAMES = ("settings", "data_management", "resume_builder", "interview_management")


@pytest.mark.parametrize(("module", "other"), [(one, two) for one in NAMES for two in NAMES if one != two])
def test_modules_do_not_import_each_other_or_the_application(module, other):
    for path in (MODULES / module).rglob("*.py"):
        assert not _breaches(module, other, _imports(path.read_text(), _package(path))), path


@pytest.mark.parametrize(("source", "package", "caught"), [
    ("from ..data_management.service import X", "app.modules.settings", "app.modules.data_management.service"),
    ("from ...data_management import service", "app.modules.settings.web", "app.modules.data_management"),
    ("from .. import data_management", "app.modules.settings", "app.modules.data_management"),
    ("from .... import installed", "app.modules.settings.web", "app.installed"),
    ("import app.modules.data_management.service", "app.modules.settings", "app.modules.data_management.service"),
])
def test_a_cross_module_import_is_caught_however_it_is_written(source, package, caught):
    assert _breaches("settings", "data_management", _imports(source, package)) == [caught]


@pytest.mark.parametrize("source", ["from .service import X", "from ..live import SnapshotLive",
                                    "from . import service", "from app.module import Module"])
def test_imports_within_the_module_or_of_the_contract_are_allowed(source):
    assert _breaches("settings", "data_management", _imports(source, "app.modules.settings.web")) == []
