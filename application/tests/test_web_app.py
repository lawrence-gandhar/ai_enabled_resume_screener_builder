"""The shared web application takes its sign-in from the service that builds it."""

import pytest
from litestar import get
from litestar.stores.memory import MemoryStore
from litestar.testing import TestClient
from service_kit.app import LoginPage, Product, build_resources, create_web_app
from service_kit.auth.guards import require
from service_kit.auth.limiter import MemoryLoginLimiter
from service_kit.config import CoreSettings, load
from service_kit.db import Base
from service_kit.permissions import Actor
from sqlalchemy import create_engine
from ui_kit import Brand

PASSWORD = "stub-password"


class Stub:
    """One account whose session is kept under a stamp, not the username."""

    async def verify(self, username, password):
        return Actor("sam", is_admin=True, session_id="stamp-1") if (username, password) == ("sam", PASSWORD) else None

    async def actor_for(self, session_id):
        return Actor("sam", is_admin=True, session_id="stamp-1") if session_id == "stamp-1" else None

    async def known_name(self, username):
        return "sam" if username == "sam" else "unknown"


@get("/t/{number:int}", guards=[require("view", "t")])
async def target(number: int) -> str:
    return f"target {number}"


@pytest.fixture
def make(settings_values, tmp_path):
    values = {k: settings_values[k] for k in
              ("environment", "secret_key", "database_url", "redis_url", "cookie_secure")}
    Base.metadata.create_all(create_engine(values["database_url"].replace("+aiosqlite", "")))
    clients = []

    def build(**product_options):
        settings = load(CoreSettings, **values)
        product = Product(Brand("Test"), "test", (), {}, LoginPage("p", "s", "d", "n", ()), **product_options)
        app = create_web_app(
            settings, build_resources(settings), product, authenticator=Stub(), shared_handlers=(),
            session_namespace="stub_sessions", template_dirs=[], vendor_dir=tmp_path, handlers=[target], state={},
            stores={"sessions": MemoryStore()}, limiter=MemoryLoginLimiter(), health_checks={})
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        client.get("/login")
        return client

    yield build
    for client in clients:
        client.__exit__(None, None, None)


def sign_in(client, username="sam", password=PASSWORD, **more):
    data = {"username": username, "password": password, "_csrf_token": client.cookies.get("test_csrftoken")} | more
    return client.post("/login", data=data, follow_redirects=False)


def test_a_service_signs_in_its_own_accounts(make):
    client = make()
    assert sign_in(client, "admin", "correct-horse-battery").status_code == 401
    assert sign_in(client).status_code == 303
    assert client.get("/t/7").text == "target 7"


def test_only_listed_shared_pages_exist(make):
    client = make()
    sign_in(client)
    assert client.get("/audit").status_code == 404


def test_login_returns_to_the_requested_page(make):
    client = make(return_to=r"/t/[0-9]+")
    sent = client.get("/t/7", follow_redirects=False)
    assert sent.headers["location"] == "/login?next=%2Ft%2F7"
    assert 'name="next" value="/t/7"' in client.get(sent.headers["location"]).text
    assert sign_in(client, next="/t/7").headers["location"] == "/t/7"
    assert client.get("/login?next=/t/8", follow_redirects=False).headers["location"] == "/t/8"


@pytest.mark.parametrize("address", ["//evil.example", "https://evil.example/t/1", "/t/1/../../audit", "/audit",
                                     "/t/1\n"])
def test_a_return_address_outside_the_pattern_is_ignored(make, address):
    client = make(return_to=r"/t/[0-9]+")
    assert sign_in(client, next=address).headers["location"] == "/"


def test_without_a_pattern_nothing_is_returned_to(make):
    client = make()
    assert client.get("/t/7", follow_redirects=False).headers["location"] == "/login"
    assert sign_in(client, next="/t/7").headers["location"] == "/"


def test_any_exceeded_limit_blocks_and_success_resets_only_the_first(make):
    client = make(login_limits=lambda address, name: [(f"{address}:{name}", 2), (address, 4)])
    for _ in range(2):
        assert sign_in(client, password="wrong").status_code == 401
    assert sign_in(client, password="wrong").status_code == 429  # the name's limit
    assert sign_in(client, "kim").status_code == 401  # another name is not blocked
    assert sign_in(client, "lee").status_code == 401
    assert sign_in(client, "max").status_code == 429  # the address's limit, shared by every name


def test_good_logins_do_not_use_up_the_shared_limit(make):
    client = make(login_limits=lambda address, name: [(f"{address}:{name}", 2), (address, 3)])
    for _ in range(6):
        assert sign_in(client).status_code == 303
