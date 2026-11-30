import asyncio
import re

import pytest
from litestar.stores.memory import MemoryStore
from litestar.testing import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.audit.models import AuditEvent
from app.auth.limiter import MemoryLoginLimiter
from app.db import Base
from app.main import create_app
from app.config import load_settings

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
def client(settings_values, database, health):
    settings_values["database_url"] = str(database.url).replace("sqlite:", "sqlite+aiosqlite:")
    app = create_app(load_settings(**settings_values), stores={"sessions": MemoryStore()},
                     limiter=MemoryLoginLimiter(), health_checks=health)
    with TestClient(app) as test_client:
        yield test_client


def token(client) -> str:
    client.get("/login")
    return client.cookies.get("csrftoken")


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
    client.cookies.set("session", planted)
    response = login(client)
    issued = re.search(r"(?:^|, )session=([0-9a-f]+)", response.headers["set-cookie"]).group(1)
    assert issued != planted
    client.cookies.clear()
    client.cookies.set("session", planted)
    assert client.get("/", follow_redirects=False).status_code == 303


def test_logout_ends_the_session_even_if_cookie_is_replayed(client):
    login(client)
    session_id = client.cookies.get("session")
    client.post("/logout", data={"_csrf_token": client.cookies.get("csrftoken")}, follow_redirects=False)
    client.cookies.set("session", session_id)
    assert client.get("/", follow_redirects=False).status_code == 303


def test_logins_and_logouts_are_audited_without_secrets(client, database):
    login(client, username=PASSWORD, password="oops")
    login(client)
    client.post("/logout", data={"_csrf_token": client.cookies.get("csrftoken")})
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

    monkeypatch.setattr("app.health.TIMEOUT_SECONDS", 0.05)
    health["redis"] = hang
    assert client.get("/health").status_code == 503


def test_stylesheets_are_served_and_templates_are_not(client):
    assert client.get("/static/components/tile/tile.css").status_code == 200
    assert client.get("/static/tokens/tokens.css").status_code == 200
    assert client.get("/static/components/tile/tile.html").status_code == 404


def test_username_is_escaped_on_the_login_page(client):
    response = login(client, username='"><script>x</script>', password="wrong")
    assert "<script>x" not in response.text
