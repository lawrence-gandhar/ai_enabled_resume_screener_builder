"""One sign-in for the Admin and for staff; staff reach nothing of the Admin's."""

from html import unescape

import pytest
from litestar.stores.memory import MemoryStore
from litestar.testing import TestClient
from service_kit.auth.limiter import MemoryLoginLimiter
from service_kit.db import Base
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.main import create_app
from app.modules.academy.models import Category, CourseStatus, StatusTransition
from app.modules.academy.statuses.seed import SEED_STATUSES, SEED_TRANSITIONS
from tests.interview_management.conftest import world  # noqa: F401  (fixture)
from tests.interview_management.test_portal import SECRET, Admin, ok
from tests.resume_builder.fakes import MemoryVectorStore

ADMIN_PASSWORD = "correct-horse-battery"
ADMIN_ONLY = ["/interview/results", "/audit", "/settings"]


@pytest.fixture
def admin(world):  # noqa: F811
    engine = create_engine(world.settings.database_url.get_secret_value().replace("+aiosqlite", ""))
    Base.metadata.create_all(engine)
    with Session(engine) as session:  # the Academy's statuses come from its migration, which these tests skip
        session.add_all([CourseStatus(key=key, label=label, tone=tone, sort=sort, in_catalog=in_catalog,
                                      author_can_edit=author_can_edit, is_initial=is_initial, awaiting_review=awaiting_review)
                         for key, label, tone, sort, in_catalog, author_can_edit, is_initial,
                         awaiting_review in SEED_STATUSES])
        session.add(Category(name="General"))
        session.flush()
        ids = {status.key: status.id for status in session.scalars(select(CourseStatus)).all()}
        session.add_all([StatusTransition(action=action, label=label, from_status_id=ids[source],
                                          to_status_id=ids[target], role=role, needs_feedback=feedback, sort=sort)
                         for action, label, source, target, role, feedback, sort in SEED_TRANSITIONS])
        session.commit()
    return Admin(world)


@pytest.fixture
def web(admin, world):  # noqa: F811
    app = create_app(world.settings, stores={"sessions": MemoryStore()}, limiter=MemoryLoginLimiter(),
                     health_checks={"database": ok, "redis": ok}, queue=world.queue, embedder=world.embedder,
                     model=world.model, vectors=MemoryVectorStore(), model_status=world.model,
                     document_vectors=world.vectors)
    with TestClient(app) as client:
        client.db_url = world.settings.database_url.get_secret_value().replace("+aiosqlite", "")  # for tests that set up courses directly
        yield client


def staff(admin, username="sam"):
    data = {"name": username.title(), "username": username, "kind": "staff", "password": SECRET}
    return admin(lambda s: s.participants.create("admin", data))[0]


def sign_in(web, username, password):
    web.get("/login")
    data = {"username": username, "password": password, "_csrf_token": web.cookies.get("app_csrftoken")}
    return web.post("/login", data=data, follow_redirects=False)


def get(web, path):
    return web.get(path, follow_redirects=False)


def test_staff_signs_in_and_sees_only_staff_menu(admin, web):
    staff(admin)
    assert sign_in(web, "sam", SECRET).status_code == 303
    hrefs = {href for _, href, _, _ in web.app.state.product.staff_navigation}
    assert not hrefs & {"/", "/audit", "/connections", "/people", "/requirements", "/settings", "/interview/results"}
    assert get(web, "/login").status_code == 303  # signed in: sent on, never shown the sign-in page
    for admin_entry in ("/connections", "/people", "/requirements", "/audit", "/interview/participants"):
        assert get(web, admin_entry).status_code == 403


def test_the_page_header_shows_the_staff_members_name_not_the_session_id(admin, web):
    row = staff(admin, "sam")
    sign_in(web, "sam", SECRET)
    page = unescape(web.get("/", follow_redirects=True).text)
    assert "Sam" in page and row.session_stamp not in page


def test_the_staff_menu_has_the_dashboard_first_and_tests_and_results_inside_the_academy_dropdown(admin, web):
    items = web.app.state.product.staff_navigation
    assert items[0][:2] == ("Dashboard", "/staff") and items[0][3] == ""
    academy = [label for label, _, _, group in items if group == "Academy"]
    assert academy[-2:] == ["Tests", "My results"] and "Dashboard" not in academy
    assert {group for _, _, _, group in items} == {"", "Academy"}  # no separate Staff Learning group
    assert [group for *_, group in items].count("") == 1


@pytest.mark.parametrize("path", ADMIN_ONLY)
def test_staff_gets_403_on_interview_results_audit_and_settings(admin, web, path):
    staff(admin)
    sign_in(web, "sam", SECRET)
    assert get(web, path).status_code == 403


def test_candidate_cannot_sign_in_and_message_matches_wrong_password(admin, web):
    admin.participant("asha")
    wrong = sign_in(web, "admin", "not-the-password")
    candidate = sign_in(web, "asha", SECRET)
    assert candidate.status_code == wrong.status_code == 401
    assert "Incorrect username or password" in candidate.text and "Incorrect username or password" in wrong.text


def test_staff_changed_to_candidate_is_refused_on_next_request(admin, web):
    row = staff(admin)
    sign_in(web, "sam", SECRET)
    assert get(web, "/interview/results").status_code == 403
    admin(lambda s: s.participants.update("admin", row.id, {"name": "Sam", "kind": "candidate"}))
    assert get(web, "/interview/results").status_code == 303
    assert get(web, "/interview/results").headers["location"].startswith("/login")


def test_disabled_staff_is_refused_on_next_request(admin, web):
    row = staff(admin)
    sign_in(web, "sam", SECRET)
    assert get(web, "/interview/results").status_code == 403
    admin(lambda s: s.participants.set_enabled("admin", row.id, False))
    assert get(web, "/interview/results").headers["location"].startswith("/login")
    assert sign_in(web, "sam", SECRET).status_code == 401


def test_deleted_staff_is_refused_on_next_request(admin, web):
    row = staff(admin)
    sign_in(web, "sam", SECRET)
    admin(lambda s: s.participants.delete("admin", row.id))
    assert get(web, "/interview/results").headers["location"].startswith("/login")


def test_admin_login_and_menu_unchanged(admin, web):
    staff(admin)
    assert sign_in(web, "admin", ADMIN_PASSWORD).headers["location"] == "/"
    page = web.get("/").text
    for entry in ("/connections", "/audit", "/interview/results", "/settings"):
        assert f'href="{entry}"' in page
    assert get(web, "/interview/results").status_code == 200


def test_staff_root_redirects_to_staff_dashboard(admin, web):
    staff(admin)
    sign_in(web, "sam", SECRET)
    reply = get(web, "/")
    assert reply.status_code == 303 and reply.headers["location"] == "/staff"


def test_without_an_exam_module_the_gateway_is_none():
    from app.installed import exam_gateway

    assert exam_gateway([]) is None


def test_a_flip_of_kind_never_revives_an_old_session(admin, web):
    row = staff(admin)
    sign_in(web, "sam", SECRET)
    admin(lambda s: s.participants.update("admin", row.id, {"name": "Sam", "kind": "candidate"}))
    assert get(web, "/staff").headers["location"].startswith("/login")
    admin(lambda s: s.participants.update("admin", row.id, {"name": "Sam", "kind": "staff"}))
    assert get(web, "/staff").status_code == 303 and get(web, "/staff").headers["location"].startswith("/login")
    assert sign_in(web, "sam", SECRET).status_code == 303


def test_a_candidate_made_staff_can_sign_in_at_the_admin_app(admin, web):
    row = admin.participant("asha")
    assert sign_in(web, "asha", SECRET).status_code == 401
    admin(lambda s: s.participants.update("admin", row.id, {"name": "Asha", "kind": "staff"}))
    assert sign_in(web, "asha", SECRET).status_code == 303
    assert get(web, "/staff").status_code == 200


def test_the_participant_delete_confirmation_warns_that_progress_goes_too(admin, web):
    staff(admin)
    sign_in(web, "admin", ADMIN_PASSWORD)
    assert "Their attempts and progress are deleted too" in unescape(web.get("/interview/participants").text)
