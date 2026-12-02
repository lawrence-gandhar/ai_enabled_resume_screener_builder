"""The test portal: participants sign in and see their own tests, and nothing else is there."""

import asyncio
from html import unescape

import pytest
from litestar.stores.memory import MemoryStore
from litestar.testing import TestClient
from service_kit.audit.repository import SqlAuditRepository
from service_kit.audit.service import AuditService
from service_kit.auth.limiter import MemoryLoginLimiter
from service_kit.config import CoreSettings, load
from service_kit.db import Base, create_engine_and_sessions
from sqlalchemy import create_engine

from app import modules
from app.main import create_app
from app.modules.interview_management.container import build_services
from app.modules.resume_builder.models import Requirement
from app.portal import create_portal
from tests.resume_builder.fakes import MemoryVectorStore

SECRET = "open-sesame-42"
HIDDEN = ("Internal hiring notes", "Secret must-have", "Secret nice-to-have")
MISSING = "This link doesn't open a test for this account."


async def ok() -> None:
    return None


class Admin:
    """What the Admin does, on the database the portal reads."""

    def __init__(self, world):
        self.world = world

    def __call__(self, action):
        async def main():
            engine, sessions = create_engine_and_sessions(self.world.settings.database_url.get_secret_value())
            audit = AuditService(SqlAuditRepository(sessions))
            services = build_services(self.world.settings, sessions, audit,
                                      requirements=modules.resume_builder.directory(sessions),
                                      queue=self.world.queue, embedder=self.world.embedder, model=self.world.model,
                                      vectors=self.world.vectors)
            try:
                return await action(services)
            finally:
                await engine.dispose()

        return asyncio.run(main())

    def participant(self, username="asha"):
        data = {"name": username.title(), "username": username, "kind": "candidate", "password": SECRET}
        return self(lambda s: s.participants.create("admin", data))[0]

    def requirement(self, title="Python developer"):
        async def add(s):
            row = Requirement(title=title, description=HIDDEN[0], must_have=[HIDDEN[1]], nice_to_have=[HIDDEN[2]])
            await s.repository.add(row)
            return row.id

        return self(add)

    def assign(self, participant_id, requirement_id) -> str:
        async def action(s):
            await s.assignments.set_for_requirement("admin", requirement_id, [participant_id], [participant_id])
            found = await s.assignments.for_requirement(requirement_id)
            return next(a.id for a, p in found if p.id == participant_id)

        return self(action)


@pytest.fixture
def admin(world):
    Base.metadata.create_all(create_engine(world.settings.database_url.get_secret_value().replace("+aiosqlite", "")))
    return Admin(world)


@pytest.fixture
def client(admin, settings_values):
    # Only what the portal is given: no Admin login and no encryption key.
    settings = load(CoreSettings, **{name: settings_values[name] for name in
                                     ("environment", "secret_key", "database_url", "redis_url", "cookie_secure")})
    app = create_portal(settings, stores={"sessions": MemoryStore()}, limiter=MemoryLoginLimiter(),
                        health_checks={"database": ok, "redis": ok})
    with TestClient(app) as test_client:
        test_client.get("/login")
        yield test_client


def sign_in(client, username="asha", password=SECRET, **more):
    client.get("/login")
    data = {"username": username, "password": password, "_csrf_token": client.cookies.get("portal_csrftoken")} | more
    return client.post("/login", data=data, follow_redirects=False)


def get(client, path):
    return client.get(path, follow_redirects=False)


def signed_out(client):
    return get(client, "/").headers.get("location") == "/login"


def test_a_participant_sees_only_their_assigned_tests(client, admin):
    asha, ben = admin.participant(), admin.participant("ben")
    mine = admin.assign(asha.id, admin.requirement())
    admin.assign(ben.id, admin.requirement("Data analyst"))
    assert signed_out(client)
    assert sign_in(client).headers["location"] == "/"
    page = client.get("/").text
    assert "My tests" in page and "Python developer" in page and f'href="/tests/{mine}"' in page
    assert "Data analyst" not in page and "asha" in page and "Log out" in page
    assert "ui-sidebar__link" not in page and 'id="panel"' not in page
    opened = unescape(client.get(f"/tests/{mine}").text)
    assert "Python developer" in opened and "This test isn't open yet." in opened and "My tests" in opened
    assert not any(text in page + opened for text in HIDDEN)


def test_nothing_assigned_says_so(client, admin):
    admin.participant()
    sign_in(client)
    assert "No tests are assigned to you yet." in client.get("/").text


def test_a_link_asks_for_login_then_opens_the_test(client, admin):
    link = f"/tests/{admin.assign(admin.participant().id, admin.requirement())}"
    sent = get(client, link).headers["location"]
    assert sent.startswith("/login?next=")
    assert f'value="{link}"' in client.get(sent).text
    assert sign_in(client, next=link).headers["location"] == link
    assert get(client, link).status_code == 200


@pytest.mark.parametrize("address", ["//evil.example", "https://evil.example/tests/" + "a" * 32,
                                     "//evil.example/tests/" + "a" * 32, "/tests/../audit"])
def test_a_crafted_return_address_stays_on_the_portal(client, admin, address):
    admin.participant()
    assert sign_in(client, next=address).headers["location"] == "/"


def test_only_the_assigned_account_can_open_a_link(client, admin):
    asha, ben = admin.participant(), admin.participant("ben")
    role, gone = admin.requirement(), admin.requirement("Leaving")
    link, doomed = admin.assign(asha.id, role), admin.assign(asha.id, gone)
    sign_in(client, "ben")
    for address in (f"/tests/{link}", "/tests/" + "0" * 32, "/tests/nonsense"):
        reply = get(client, address)
        assert reply.status_code == 404 and MISSING in unescape(reply.text) and "Log out" in reply.text
        assert "Python developer" not in reply.text
    sign_in(client)
    assert get(client, f"/tests/{link}").status_code == 200

    async def remove(s):
        await s.assignments.set_for_requirement("admin", role, [asha.id], [])
        await s.repository.remove(Requirement, Requirement.id == gone)

    admin(remove)
    for address in (f"/tests/{link}", f"/tests/{doomed}"):
        assert get(client, address).status_code == 404
    assert "No tests are assigned to you yet." in client.get("/").text


@pytest.mark.parametrize("change", ["reset", "disable", "delete"])
def test_reset_disable_and_delete_sign_the_participant_out(client, admin, change):
    row = admin.participant()
    sign_in(client)
    assert get(client, "/").status_code == 200
    actions = {"reset": lambda s: s.participants.reset_password("admin", row.id, {"password": ""}),
               "disable": lambda s: s.participants.set_enabled("admin", row.id, False),
               "delete": lambda s: s.participants.delete("admin", row.id)}
    admin(actions[change])
    assert signed_out(client) and sign_in(client).status_code == 401


def test_the_admin_cannot_sign_in_to_the_portal(client, admin):
    assert sign_in(client, "admin", "correct-horse-battery").status_code == 401
    assert signed_out(client)


def test_a_participant_cannot_sign_in_to_the_admin_app(admin, world):
    admin.participant()
    app = create_app(world.settings, stores={"sessions": MemoryStore()}, limiter=MemoryLoginLimiter(),
                     health_checks={"database": ok, "redis": ok}, queue=world.queue, embedder=world.embedder,
                     model=world.model, vectors=MemoryVectorStore(), model_status=world.model,
                     document_vectors=world.vectors)
    with TestClient(app) as web:
        web.get("/login")
        reply = web.post("/login", data={"username": "asha", "password": SECRET,
                                         "_csrf_token": web.cookies.get("app_csrftoken")}, follow_redirects=False)
        assert reply.status_code == 401


@pytest.mark.parametrize("path", ["/audit", "/connections", "/people", "/requirements", "/interview/documents",
                                  "/interview/participants", "/interview/requirements"])
def test_admin_pages_do_not_exist_on_the_portal(client, admin, path):
    admin.participant()
    assert get(client, path).status_code == 404
    sign_in(client)
    assert get(client, path).status_code == 404


def test_the_portal_uses_its_own_cookies(client, admin):
    admin.participant()
    sign_in(client)
    assert {"portal_session", "portal_csrftoken"} <= set(client.cookies.keys())
    assert not any(name.startswith("app_") for name in client.cookies.keys())


def test_logging_out_ends_the_session(client, admin):
    admin.participant()
    sign_in(client)
    client.post("/logout", data={"_csrf_token": client.cookies.get("portal_csrftoken")})
    assert signed_out(client)


def test_sign_in_accepts_spacing_and_case(client, admin):
    admin.participant("asha@x.com")
    assert sign_in(client, "  Asha@X.com ").status_code == 303


def test_one_users_failures_do_not_block_another(client, admin):
    admin.participant()
    admin.participant("ben")
    for _ in range(5):
        assert sign_in(client, "asha", "wrong-password").status_code == 401
    for name in ("asha", " ASHA "):
        assert sign_in(client, name).status_code == 429
    for _ in range(60):  # a blocked name uses up nothing that others share
        sign_in(client, "asha")
    assert sign_in(client, "ben").status_code == 303


def test_the_fifty_first_attempt_from_an_address_is_blocked(client, admin):
    admin.participant()
    for number in range(50):
        assert sign_in(client, f"guess{number}", "wrong-password").status_code == 401
    assert sign_in(client).status_code == 429


def test_portal_logins_are_audited_without_secrets(client, admin):
    admin.participant()
    sign_in(client, SECRET, "whatever-else")
    sign_in(client, "asha", "wrong-password")
    sign_in(client)

    events = admin(lambda s: s.audit.recent(10))
    logins = [(e.actor, e.target, e.outcome) for e in events if e.action == "login"]
    assert sorted(logins) == [("asha", "test portal", "failure"), ("asha", "test portal", "success"),
                              ("unknown", "test portal", "failure")]
    assert SECRET not in str([vars(e) for e in events])
