"""The Settings page: edit a draft, test it, and reload it, with keys never shown back."""

import base64

import pytest
from litestar.stores.memory import MemoryStore
from litestar.testing import TestClient
from service_kit.audit.models import AuditEvent
from service_kit.auth.limiter import MemoryLoginLimiter
from service_kit.db import Base
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.config import load_settings
from app.main import create_app
from app.modules.settings.models import SettingSnapshot
from tests.resume_builder.fakes import FakeEmbedder, FakeModel, MemoryVectorStore, RecordingQueue

HTMX = {"HX-Request": "true"}
CHAT_KEY, EMBED_KEY = "sk-chat-from-env-a12e", "sk-embed-from-env-7cd0"
NEW_CHAT_KEY, NEW_EMBED_KEY = "sk-chat-typed-in-5555", "sk-embed-typed-in-6666"
KEYS = (CHAT_KEY, EMBED_KEY, NEW_CHAT_KEY, NEW_EMBED_KEY)
ENV = {"llm_url": "http://gateway:4000", "llm_chat_key": CHAT_KEY, "llm_embed_key": EMBED_KEY,
       "llm_chat_model": "chat-a", "llm_embed_model": "embed-a", "llm_timeout": 600, "llm_context_size": 8192,
       "max_upload_mb": 50, "max_pages": 20, "interview_max_pages": 200, "portal_url": "http://portal:8001"}
FORM = {"gateway_url": "http://gateway:4000", "chat_key": "", "embed_key": "", "chat_model": "chat-a",
        "embed_model": "embed-a", "timeout": "600", "context_size": "8192", "analysis_concurrency": "2", "max_upload_mb": "50",
        "max_pages": "20", "interview_max_pages": "200", "portal_url": "http://portal:8001"}
BANNER = "Saved changes are not applied yet."
VECTORIZE = "Vectorize documents and CVs again"


class FakeTester:
    """Stands in for the gateway check; answers with the code it is given."""

    def __init__(self) -> None:
        self.result: str | None = None
        self.configs: list = []

    async def __call__(self, config) -> str | None:
        self.configs.append(config)
        return self.result


@pytest.fixture
def tester():
    return FakeTester()


@pytest.fixture
def make_app(settings_values, tester, monkeypatch):
    monkeypatch.setenv("PORTAL_BIND", "10.1.2.3")
    monkeypatch.setenv("PORTAL_PORT", "9001")
    Base.metadata.create_all(create_engine(settings_values["database_url"].replace("+aiosqlite", "")))

    def make(**changes):
        async def ok() -> None:
            return None

        model = FakeModel()
        settings = load_settings(**(settings_values | ENV | changes))
        return create_app(settings, stores={"sessions": MemoryStore()}, limiter=MemoryLoginLimiter(),
                          health_checks={"database": ok, "redis": ok}, queue=RecordingQueue(),
                          embedder=FakeEmbedder(), model=model, vectors=MemoryVectorStore(), model_status=model,
                          document_vectors=MemoryVectorStore(), gateway_tester=tester)

    return make


def signed_in(app):
    test_client = TestClient(app)
    test_client.__enter__()
    test_client.get("/login")
    test_client.post("/login", data={"username": "admin", "password": "correct-horse-battery",
                                     "_csrf_token": test_client.cookies.get("app_csrftoken")})
    return test_client


@pytest.fixture
def client(make_app):
    test_client = signed_in(make_app())
    yield test_client
    test_client.__exit__(None, None, None)


def post(client, path, data=None):
    headers = HTMX | {"x-csrftoken": client.cookies.get("app_csrftoken")}
    return client.post(path, data=data or {}, headers=headers, follow_redirects=False)


def save(client, **changes):
    return post(client, "/settings", FORM | changes)


def live(client):
    return client.app.state.settings_live.current()


def events(settings_values):
    with Session(create_engine(settings_values["database_url"].replace("+aiosqlite", ""))) as session:
        return session.scalars(select(AuditEvent).order_by(AuditEvent.id)).all()


def test_page_shows_three_sections_and_masked_keys(client):
    page = client.get("/settings")
    assert page.status_code == 200
    for shown in ("API Management", "File Management", "Portal Management", "•••• a12e", "•••• 7cd0",
                  "from .env", "Test connection", "Reload settings"):
        assert shown in page.text, shown
    assert 'value="http://gateway:4000"' in page.text and 'value="chat-a"' in page.text
    assert ".env is ignored" in page.text and BANNER not in page.text


def test_page_never_contains_a_full_key(client, tester):
    assert not any(key in client.get("/settings").text for key in KEYS)
    saved = save(client, chat_key=NEW_CHAT_KEY, embed_key=NEW_EMBED_KEY)
    assert saved.status_code == 204
    page = client.get("/settings").text
    assert "•••• 5555" in page and "•••• 6666" in page
    tester.result = "model_unauthorized"
    tested = post(client, "/settings/test")
    assert "The gateway refused the API key." in tested.text
    refused = post(client, "/settings/reload")
    bad = save(client, chat_key=NEW_CHAT_KEY, timeout="1")
    for text in (page, saved.text, tested.text, refused.text, bad.text, client.get("/settings").text):
        assert not any(key in text for key in KEYS)


def test_save_shows_a_not_applied_banner(client):
    client.get("/settings")
    reply = save(client, timeout="300")
    assert reply.status_code == 204 and reply.headers["hx-redirect"] == "/settings?notice=saved"
    page = client.get("/settings?notice=saved").text
    assert BANNER in page and "Settings saved." in page
    assert 'value="300"' in page
    assert live(client).gateway.timeout == 600 and live(client).revision == 0


def test_save_with_bad_values_shows_field_errors(client):
    client.get("/settings")
    reply = save(client, timeout="2", gateway_url="ftp://gateway", chat_model="")
    assert reply.status_code == 200 and 'id="settings-form"' in reply.text
    for shown in ("Fix the highlighted fields.", "Enter a number from 5 to 3600.",
                  "Enter an address starting with http:// or https://.", "Enter a name.", "•••• a12e"):
        assert shown in reply.text, shown
    assert 'value="ftp://gateway"' in reply.text  # what was typed stays, to be corrected
    assert BANNER not in client.get("/settings").text


def test_reload_applies_and_clears_the_banner(client):
    client.get("/settings")
    save(client, timeout="300", max_pages="33")
    reply = post(client, "/settings/reload")
    assert reply.status_code == 204 and reply.headers["hx-redirect"] == "/settings?notice=reloaded"
    assert live(client).revision == 1 and live(client).gateway.timeout == 300 and live(client).max_pages == 33
    page = client.get("/settings?notice=reloaded").text
    assert BANNER not in page and "Settings reloaded." in page and "revision 1" in page


def test_failed_test_blocks_reload_and_anyway_applies(client, tester):
    client.get("/settings")
    save(client, timeout="300")
    tester.result = "model_unreachable"
    refused = post(client, "/settings/reload")
    assert refused.status_code == 200
    assert "The AI gateway cannot be reached." in refused.text
    assert 'name="anyway"' in refused.text and "Reload anyway" in refused.text
    assert live(client).revision == 0 and BANNER in client.get("/settings").text
    applied = post(client, "/settings/reload", {"anyway": "1"})
    assert applied.status_code == 204 and live(client).revision == 1 and live(client).gateway.timeout == 300


def test_embedding_model_change_warns_to_vectorize_again(client):
    client.get("/settings")
    save(client, timeout="300")
    assert VECTORIZE not in client.get("/settings").text
    save(client, embed_model="embed-b")
    assert VECTORIZE in client.get("/settings").text
    reply = post(client, "/settings/reload")
    assert reply.headers["hx-redirect"] == "/settings?notice=reloaded_embedding"
    page = client.get(reply.headers["hx-redirect"]).text
    assert VECTORIZE in page and live(client).gateway.embed_model == "embed-b"


def test_portal_bind_and_port_are_read_only(client, monkeypatch):
    page = client.get("/settings").text
    assert "10.1.2.3:9001" in page and "PORTAL_BIND" in page and "PORTAL_PORT" in page
    assert 'name="portal_bind"' not in page and 'name="portal_port"' not in page
    save(client, portal_bind="0.0.0.0", portal_port="1")
    assert "10.1.2.3:9001" in client.get("/settings").text
    monkeypatch.delenv("PORTAL_BIND")
    monkeypatch.delenv("PORTAL_PORT")
    assert "unknown:unknown" in client.get("/settings").text


def test_audit_has_no_keys(client, tester, settings_values):
    client.get("/settings")
    save(client, chat_key=NEW_CHAT_KEY, embed_key=NEW_EMBED_KEY)
    post(client, "/settings/test")
    post(client, "/settings/reload")
    tester.result = "model_unauthorized"
    post(client, "/settings/reload", {"anyway": "1"})
    found = [event for event in events(settings_values) if event.action.startswith("settings.")]
    assert {event.action for event in found} == {"settings.save", "settings.test", "settings.reload"}
    for event in found:
        assert not any(key in f"{event.detail} {event.target} {event.outcome}" for key in KEYS)
    audit = client.get("/audit").text
    for label in ("Saved settings", "Tested the AI gateway", "Reloaded settings"):
        assert label in audit


def test_page_needs_admin(make_app):
    with TestClient(make_app()) as anonymous:
        response = anonymous.get("/settings", follow_redirects=False)
        assert response.status_code == 303 and response.headers["location"].startswith("/login")
    client = signed_in(make_app())
    try:
        class NoSettings:
            def allows(self, actor, permission, target):
                return permission != "manage_settings"

        client.app.state.permissions = NoSettings()
        assert client.get("/settings").status_code == 403
        assert post(client, "/settings", FORM).status_code == 403
        assert post(client, "/settings/reload").status_code == 403
        assert post(client, "/settings/test").status_code == 403
        assert client.get("/").status_code == 200
    finally:
        client.__exit__(None, None, None)


def test_page_says_when_stored_keys_cannot_be_read(make_app, client):
    client.get("/settings")  # seeds the draft, sealing the keys with the first encryption key
    other = signed_in(make_app(encryption_key=base64.b64encode(b"j" * 32).decode()))
    try:
        assert "The stored API keys cannot be read. Enter them again." in other.get("/settings").text
    finally:
        other.__exit__(None, None, None)
    assert "cannot be read" not in client.get("/settings").text


def test_test_connection_reports_the_result_only(client, tester):
    client.get("/settings")
    reply = post(client, "/settings/test")
    assert reply.status_code == 200 and reply.headers["hx-reswap"] == "none"
    assert "The gateway answered" in reply.text and tester.configs[-1].url == "http://gateway:4000"
    tester.result = "model_missing"
    assert "does not offer the configured model" in post(client, "/settings/test").text


def test_dashboard_shows_the_live_revision_and_a_pending_draft(client):
    client.get("/settings")
    page = client.get("/").text
    assert ">Settings<" in page and "Live settings" in page and "Changes waiting" not in page
    save(client, timeout="300")
    assert "Changes waiting" in client.get("/").text
    post(client, "/settings/reload")
    page = client.get("/").text
    assert "Revision 1" in page and "Changes waiting" not in page


def broken_snapshot(settings_values, **changes):
    values = {name: {"value": value} for name, value in FORM.items() if name not in ("chat_key", "embed_key")}
    values |= {"chat_key": {"token": "", "key_id": ""}, "embed_key": {"token": "", "key_id": ""}} | changes
    with Session(create_engine(settings_values["database_url"].replace("+aiosqlite", ""))) as session:
        session.add(SettingSnapshot(revision=1, values=values, created_by="admin"))
        session.commit()


def test_a_database_failure_while_refreshing_does_not_break_pages(client, caplog):
    async def down():
        raise ConnectionError("password=hunter2 database is down")

    client.app.state.settings_live._repository.latest_revision = down
    assert client.get("/settings").status_code == 200
    assert client.get("/").status_code == 200
    assert TestClient(client.app).get("/login").status_code == 200
    assert "hunter2" not in caplog.text


def test_a_corrupted_snapshot_does_not_break_pages_and_keeps_last_good_values(client, settings_values, caplog):
    broken_snapshot(settings_values, timeout={"value": "secret-bad-number"})
    assert client.get("/settings").status_code == 200
    assert client.get("/").status_code == 200
    assert live(client).revision == 0 and live(client).gateway.timeout == 600
    assert "secret-bad-number" not in caplog.text


def test_a_snapshot_missing_a_field_still_applies(client, settings_values):
    broken_snapshot(settings_values, gateway_url={"value": "http://db-gateway:9000"})
    values = None
    with Session(create_engine(settings_values["database_url"].replace("+aiosqlite", ""))) as session:
        row = session.scalars(select(SettingSnapshot)).one()
        values = dict(row.values)
        del values["interview_max_pages"]
        row.values = values
        session.commit()
    assert client.get("/settings").status_code == 200
    assert live(client).gateway.url == "http://db-gateway:9000"
    assert live(client).interview_max_pages == 200


def test_health_path_is_matched_exactly():
    from app.main import _reads_settings
    assert not _reads_settings("/health") and not _reads_settings("/static/app.css")
    assert _reads_settings("/healthx") and _reads_settings("/health/x") and _reads_settings("/staticx")
    assert _reads_settings("/login")


def test_health_and_static_do_not_refresh(make_app, monkeypatch):
    calls = []

    async def counting(installed):
        calls.append(1)

    monkeypatch.setattr("app.main.refresh_live", counting)
    with TestClient(make_app()) as anonymous:
        anonymous.get("/health")
        assert calls == []
        anonymous.get("/login")
        assert calls == [1]


def test_page_offers_the_number_of_cvs_analyzed_at_once_in_api_management(client):
    page = client.get("/settings").text
    api = page[page.index("API Management"):page.index("File Management")]
    assert "CVs analyzed at the same time" in api and 'name="analysis_concurrency"' in api
