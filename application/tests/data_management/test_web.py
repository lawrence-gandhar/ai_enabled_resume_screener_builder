import asyncio
import re

import pytest
from litestar.stores.memory import MemoryStore
from litestar.testing import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from service_kit.audit.models import AuditEvent
from service_kit.auth.limiter import MemoryLoginLimiter
from service_kit.db import Base
from app.main import create_app
from app.config import load_settings
from tests.data_management.fakes import FakeAdapter, form, resolve

PASSWORD = "correct-horse-battery"


@pytest.fixture
def database(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/web.db")
    Base.metadata.create_all(engine)
    return engine


@pytest.fixture
def health():
    async def ok() -> None:
        return None

    return {"database": ok, "redis": ok}


@pytest.fixture
def adapter():
    return FakeAdapter()


@pytest.fixture
def client(settings_values, database, health, adapter):
    settings_values["database_url"] = str(database.url).replace("sqlite:", "sqlite+aiosqlite:")
    app = create_app(load_settings(**settings_values), stores={"sessions": MemoryStore()},
                     limiter=MemoryLoginLimiter(), health_checks=health,
                     adapters={"postgresql": adapter}, resolve=resolve)
    with TestClient(app) as test_client:
        yield test_client


def token(client) -> str:
    client.get("/login")
    return client.cookies.get("app_csrftoken")


def login(client, username="admin", password=PASSWORD):
    data = {"username": username, "password": password, "_csrf_token": token(client)}
    return client.post("/login", data=data, follow_redirects=False)


def events(database):
    with Session(database) as session:
        return session.scalars(select(AuditEvent).order_by(AuditEvent.id)).all()


def test_anonymous_visitor_is_sent_to_login(client):
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/login"


def test_htmx_request_without_login_redirects_whole_page(client):
    response = client.get("/", headers={"HX-Request": "true"}, follow_redirects=False)
    assert response.headers["hx-redirect"] == "/login"


def test_login_reaches_home_with_status_tiles(client):
    response = login(client)
    assert response.status_code == 303 and response.headers["location"] == "/"
    home = client.get("/")
    assert home.status_code == 200 and "ui-tile" in home.text and "admin" in home.text
    assert home.headers["cache-control"] == "no-store"
    assert "default-src 'self'" in home.headers["content-security-policy"]


@pytest.mark.parametrize(("username", "password"), [("admin", "wrong"), ("root", PASSWORD), ("ädmin", "pässwörd-ünïcode"), ("", "")])
def test_bad_credentials_are_refused(client, username, password):
    response = login(client, username, password)
    assert response.status_code == 401
    assert "Incorrect username or password" in response.text
    assert client.get("/", follow_redirects=False).status_code == 303


def test_sixth_attempt_is_blocked_even_with_the_right_password(client):
    for _ in range(5):
        assert login(client, password="wrong").status_code == 401
    assert login(client).status_code == 429


def test_successful_login_resets_the_failure_count(client):
    for _ in range(4):
        login(client, password="wrong")
    assert login(client).status_code == 303
    assert login(client, password="wrong").status_code == 401


@pytest.mark.parametrize("path", ["/login", "/logout"])
@pytest.mark.parametrize("sent", [None, "forged" * 20])
def test_post_without_valid_csrf_token_is_refused(client, database, path, sent):
    token(client)
    data = {"username": "admin", "password": PASSWORD} | ({"_csrf_token": sent} if sent else {})
    assert client.post(path, data=data, follow_redirects=False).status_code == 403
    assert events(database) == []


def test_session_id_changes_at_login(client):
    planted = "a" * 64
    client.cookies.set("app_session", planted)
    response = login(client)
    issued = re.search(r"(?:^|, )app_session=([0-9a-f]+)", response.headers["set-cookie"]).group(1)
    assert issued != planted
    client.cookies.clear()
    client.cookies.set("app_session", planted)
    assert client.get("/", follow_redirects=False).status_code == 303


def test_logout_ends_the_session_even_if_cookie_is_replayed(client):
    login(client)
    session_id = client.cookies.get("app_session")
    client.post("/logout", data={"_csrf_token": client.cookies.get("app_csrftoken")}, follow_redirects=False)
    client.cookies.set("app_session", session_id)
    assert client.get("/", follow_redirects=False).status_code == 303


def test_logins_and_logouts_are_audited_without_secrets(client, database):
    login(client, username=PASSWORD, password="oops")
    login(client)
    client.post("/logout", data={"_csrf_token": client.cookies.get("app_csrftoken")})
    recorded = events(database)
    assert [(e.actor, e.action, e.outcome) for e in recorded] == [
        ("unknown", "login", "failure"), ("admin", "login", "success"), ("admin", "logout", "success")]
    assert PASSWORD not in str([(e.actor, e.target, e.detail) for e in recorded])


def test_health_ok(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "checks": {"database": "ok", "redis": "ok"}}


@pytest.mark.parametrize("failing", ["database", "redis"])
def test_health_names_the_failed_part_without_details(client, health, failing):
    async def broken() -> None:
        raise ConnectionError("password=hunter2")

    health[failing] = broken
    response = client.get("/health")
    assert response.status_code == 503
    assert response.json()["checks"][failing] == "failed" and "hunter2" not in response.text


def test_hanging_check_times_out(client, health, monkeypatch):
    async def hang() -> None:
        await asyncio.sleep(10)

    monkeypatch.setattr("service_kit.health.TIMEOUT_SECONDS", 0.05)
    health["redis"] = hang
    assert client.get("/health").status_code == 503


def test_stylesheets_are_served_and_templates_are_not(client):
    assert client.get("/static/components/tile/tile.css").status_code == 200
    assert client.get("/static/tokens/tokens.css").status_code == 200
    assert client.get("/static/components/tile/tile.html").status_code == 404


def test_username_is_escaped_on_the_login_page(client):
    response = login(client, username='"><script>x</script>', password="wrong")
    assert "<script>x" not in response.text


# ---- Connections

HTMX = {"HX-Request": "true"}


def post(client, path, data=None):
    body = (data or {}) | {"_csrf_token": client.cookies.get("app_csrftoken")}
    return client.post(path, data=body, headers=HTMX, follow_redirects=False)


def create(client, **changes) -> str:
    assert post(client, "/connections", form(**changes)).headers["hx-redirect"] == "/connections?notice=created"
    return re.search(r'/connections/([0-9a-f]{32})/edit', client.get("/connections").text).group(1)


@pytest.mark.parametrize("path", ["/connections", "/connections/new", "/audit"])
def test_pages_need_a_login(client, path):
    assert client.get(path, follow_redirects=False).status_code == 303


def test_empty_list_invites_adding_a_connection(client):
    login(client)
    page = client.get("/connections").text
    assert "Add connection" in page and 'hx-get="/connections/new"' in page and "<table" not in page


def test_add_panel_has_the_form_and_route(client):
    login(client)
    panel = client.get("/connections/new", headers=HTMX).text
    for name in ("name", "host", "port", "database", "username", "password", "tls_mode", "ca_certificate"):
        assert f'name="{name}"' in panel
    assert "ui-route" in panel and "<html" not in panel


def test_created_connection_is_listed_without_its_password(client):
    login(client)
    connection_id = create(client)
    for path in ("/connections", f"/connections/{connection_id}/edit", "/", "/audit"):
        text = client.get(path).text
        assert "HR system" in text or path == "/"
        assert "s3cret-value" not in text


def test_invalid_form_returns_messages_and_not_the_password(client):
    login(client)
    response = post(client, "/connections", form(host="", port="x"))
    assert response.status_code == 200 and "hx-redirect" not in response.headers
    assert "Enter one host name" in response.text and "Enter a port" in response.text
    assert "s3cret-value" not in response.text and 'value="HR system"' in response.text


def test_testing_unsaved_settings_shows_where_it_failed(client, adapter):
    login(client)
    adapter.failure = "authentication_failed"
    response = post(client, "/connections/test", form())
    assert response.status_code == 200 and "rejected the login" in response.text
    assert 'data-step="login" data-state="failed"' in response.text
    assert 'data-step="encryption" data-state="passed"' in response.text
    assert 'data-step="database" data-state="waiting"' in response.text


def test_testing_invalid_settings_explains_what_to_fix(client, adapter):
    login(client)
    response = post(client, "/connections/test", form(host=""))
    assert "Enter one host name" in response.text and adapter.calls == []


def test_testing_a_saved_connection_updates_the_list(client):
    login(client)
    connection_id = create(client)
    response = post(client, f"/connections/{connection_id}/test")
    assert "Healthy" in response.text and "Connected to PostgreSQL" in response.text


def test_disable_then_delete(client):
    login(client)
    connection_id = create(client)
    assert "Disabled" in post(client, f"/connections/{connection_id}/toggle", {"enabled": "false"}).text
    response = post(client, f"/connections/{connection_id}/delete")
    assert response.headers["hx-redirect"] == "/connections?notice=deleted"
    assert "HR system" not in client.get("/connections").text


def test_search_filters_the_list(client):
    login(client)
    create(client)
    create(client, name="Payroll", host="pay.example.com")
    page = client.get("/connections?q=payr").text
    assert "Payroll" in page and "HR system" not in page


def test_unknown_connection_is_404(client):
    login(client)
    assert client.get("/connections/" + "0" * 32 + "/edit", headers=HTMX).status_code == 404


def test_connection_names_are_escaped(client):
    login(client)
    create(client, name="<script>x</script>")
    assert "<script>x" not in client.get("/connections").text


def test_connection_changes_need_csrf(client):
    login(client)
    assert client.post("/connections", data=form(), headers=HTMX).status_code == 403


def test_notice_text_cannot_be_injected(client):
    login(client)
    assert "evil-notice" not in client.get("/connections?notice=evil-notice").text


@pytest.mark.parametrize("page", ["1", "0", "-3", "abc", "999"])
def test_audit_page_tolerates_any_page_number(client, page):
    login(client)
    response = client.get(f"/audit?page={page}")
    assert response.status_code == 200 and "ui-table" in response.text or "ui-empty" in response.text


# ---- Dashboard is the first page


def test_login_lands_on_the_dashboard(client):
    assert login(client).headers["location"] == "/"
    page = client.get("/").text
    assert "<title>Dashboard |" in page and "Overview" not in page


def test_signed_in_visitor_to_login_goes_to_the_dashboard(client):
    login(client)
    response = client.get("/login", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/"


@pytest.mark.parametrize("saved", [False, True])
def test_dashboard_leaves_connection_settings_to_the_connections_page(client, saved):
    login(client)
    if saved:
        create(client)
    page = client.get("/").text
    assert "/connections/new" not in page and "Add connection" not in page
    assert 'href="/connections"' in page  # the menu link
    assert "Connect your first database" not in page and "ui-empty__icon" not in page.split("Recent activity")[0]
