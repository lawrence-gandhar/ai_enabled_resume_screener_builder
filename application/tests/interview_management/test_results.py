"""The Admin's results: every attempt, answer by answer."""

from datetime import timedelta
from html import unescape

import pytest
from litestar.stores.memory import MemoryStore
from litestar.testing import TestClient
from service_kit.auth.limiter import MemoryLoginLimiter
from service_kit.columns import now

from app.main import create_app
from app.modules.interview_management.models import Attempt
from app.modules.resume_builder.models import Requirement
from tests.interview_management.test_portal import admin, client, get, ok, sign_in  # noqa: F401
from tests.interview_management.test_portal_quiz import attempts, post, prepare, rows
from tests.resume_builder.fakes import MemoryVectorStore

__all__ = ["admin", "client"]
PATH = "/interview/results"
HTMX = {"HX-Request": "true"}


@pytest.fixture
def web(admin, world):
    app = create_app(world.settings, stores={"sessions": MemoryStore()}, limiter=MemoryLoginLimiter(),
                     health_checks={"database": ok, "redis": ok}, queue=world.queue, embedder=world.embedder,
                     model=world.model, vectors=MemoryVectorStore(), model_status=world.model,
                     document_vectors=world.vectors)
    with TestClient(app) as test_client:
        test_client.get("/login")
        test_client.post("/login", data={"username": "admin", "password": "correct-horse-battery",
                                         "_csrf_token": test_client.cookies.get("app_csrftoken")})
        yield test_client


def take(client, admin, finish=True):
    """Asha starts the test, answers the first question rightly and the second wrongly if there is one."""
    asha, role, link = prepare(admin, count=3)
    sign_in(client)
    post(client, f"{link}/start")
    first, second, _ = rows(admin)
    sent = {"attempt": attempts(admin)[0].id, f"q_{first.id}": str(first.correct),
            f"q_{second.id}": str((second.correct + 1) % 4)}
    if finish:
        post(client, f"{link}/submit", sent)
    return asha, role, link, attempts(admin)[0]


def shown(web, address=PATH):
    return unescape(web.get(address).text)


def allow(web, attempt_id):
    return web.post(f"{PATH}/{attempt_id}/retake", follow_redirects=False,
                    headers=HTMX | {"x-csrftoken": web.cookies.get("app_csrftoken")})


def test_results_list_every_attempt(web, client, admin):
    assert "No tests taken yet." in shown(web)
    _, _, _, attempt = take(client, admin)
    page = shown(web)
    for text in ("Asha", "asha", "Python developer", "Submitted", "1 of 3", "Not passed · 3.3", "0 min",
                 f'href="{PATH}/{attempt.id}"'):
        assert text in page
    assert "Asha" in shown(web, f"{PATH}?q=PYTHON") and "No results match your search." in shown(web, f"{PATH}?q=zzz")
    home = shown(web, "/")
    assert "Tests taken" in home and "Passed" in home and f'href="{PATH}"' in home


def test_an_abandoned_attempt_is_marked_on_the_results_page(web, client, admin):
    _, _, _, attempt = take(client, admin, finish=False)
    page = shown(web)
    assert "In progress" in page and "Time ran out" not in page
    admin(lambda s: s.repository.change(Attempt, attempt.id, deadline=now() - timedelta(minutes=1)))
    page = shown(web)
    assert "Time ran out" in page and "0 of 3" in page


def test_one_attempt_shows_each_answer(web, client, admin):
    _, _, _, attempt = take(client, admin)
    page = shown(web, f"{PATH}/{attempt.id}")
    for text in ("Asha", "Python developer", "Attempt 1", "3.3 / 10", "Question 0?", "Question 1?", "Question 2?",
                 "Allow another attempt"):
        assert text in page
    assert page.count('class="ui-answer__tag ui-answer__tag--correct"') == 3
    assert page.count('class="ui-answer__tag ui-answer__tag--chosen"') == 2
    assert page.count("Not answered") == 1 and "1 of 1 mark" in page and "0 of 1 mark" in page
    assert get(web, f"{PATH}/nothing").status_code == 404


def test_a_running_attempt_offers_no_retake(web, client, admin):
    _, _, _, attempt = take(client, admin, finish=False)
    page = shown(web, f"{PATH}/{attempt.id}")
    assert "In progress" in page and "Allow another attempt" not in page
    assert "Only the latest finished attempt" in allow(web, attempt.id).text


def test_allowing_another_attempt(web, client, admin):
    _, _, link, attempt = take(client, admin)
    reply = allow(web, attempt.id)
    assert reply.headers["hx-redirect"] == f"{PATH}/{attempt.id}?notice=retake"
    page = shown(web, f"{PATH}/{attempt.id}?notice=retake")
    assert "Another attempt is allowed." in page and ">Allow another attempt<" not in page.replace("</i>", "<")
    sign_in(client)
    post(client, f"{link}/start")
    assert len(attempts(admin)) == 2
    assert "Allow another attempt" not in shown(web, f"{PATH}/{attempt.id}")
    assert "Allowed another attempt" in shown(web, "/audit")


def test_results_survive_a_deleted_requirement(web, client, admin):
    _, role, _, attempt = take(client, admin)
    admin(lambda s: s.repository.remove(Requirement, Requirement.id == role))
    assert "Python developer" in shown(web)
    assert "Question 0?" in shown(web, f"{PATH}/{attempt.id}")


def test_deleting_a_participant_removes_their_results(web, client, admin):
    asha, _, _, attempt = take(client, admin)
    admin(lambda s: s.participants.delete("admin", asha.id))
    assert "No tests taken yet." in shown(web) and get(web, f"{PATH}/{attempt.id}").status_code == 404


def test_results_text_is_escaped(web, client, admin):
    asha, _, _, attempt = take(client, admin)
    admin(lambda s: s.participants.update("admin", asha.id, {"name": "<script>alert(1)</script>", "kind": "staff"}))
    for address in (PATH, f"{PATH}/{attempt.id}"):
        page = web.get(address).text
        assert "<script>alert" not in page and "&lt;script&gt;" in page


def test_the_portal_has_no_results_pages(client, admin):
    _, _, _, attempt = take(client, admin)
    for address in (PATH, f"{PATH}/{attempt.id}"):
        assert get(client, address).status_code == 404
