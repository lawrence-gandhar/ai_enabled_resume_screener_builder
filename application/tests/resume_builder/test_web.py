import asyncio
import re

import pytest
from litestar.stores.memory import MemoryStore
from litestar.testing import TestClient
from service_kit.auth.limiter import MemoryLoginLimiter
from service_kit.db import Base
from sqlalchemy import create_engine

from app.modules.resume_builder.container import build_services
from app.main import create_app
from tests.resume_builder.fakes import pdf
from tests.resume_builder.replies import PYTHON_CV, reply
from tests.resume_builder.test_services import requirement_form

HTMX = {"HX-Request": "true"}


@pytest.fixture
def app_client(world):
    Base.metadata.create_all(create_engine(world.settings.database_url.get_secret_value().replace("+aiosqlite", "")))

    async def ok() -> None:
        return None

    app = create_app(world.settings, stores={"sessions": MemoryStore()}, limiter=MemoryLoginLimiter(),
                     health_checks={"database": ok, "redis": ok}, queue=world.queue, embedder=world.embedder,
                     model=world.model, vectors=world.vectors, model_status=world.model)
    world.model.reply = reply
    with TestClient(app) as client:
        client.get("/login")
        client.post("/login", data={"username": "admin", "password": "correct-horse-battery",
                                    "_csrf_token": client.cookies.get("app_csrftoken")})
        yield client


def headers(client):
    return HTMX | {"x-csrftoken": client.cookies.get("app_csrftoken")}


def post(client, path, data=None, files=None):
    return client.post(path, data=data or {}, files=files, headers=headers(client), follow_redirects=False)


def work(client, world):
    """Run every queued job, as the worker would."""
    state = client.app.state
    while world.queue.jobs:
        kind, item = world.queue.jobs.pop(0)
        with client.portal() as portal:
            portal.call(state.resume_builder.run_job, kind, item)


def upload(client, *files):
    return post(client, "/resumes", files=[("files", (name, data, "application/pdf")) for name, data in files])


def ready_resume(client, world) -> str:
    upload(client, ("asha.pdf", pdf(*PYTHON_CV)))
    work(client, world)
    return re.search(r"/resumes/([0-9a-f]{32})/edit", client.get("/resumes").text).group(1)


def new_requirement(client) -> str:
    response = post(client, "/requirements", requirement_form())
    assert response.headers["hx-redirect"].startswith("/requirements")
    return re.search(r"/requirements/([0-9a-f]{32})/matches", client.get("/requirements").text).group(1)


@pytest.mark.parametrize("path", ["/", "/resumes", "/requirements", "/audit"])
def test_pages_need_a_login(app_client, path):
    app_client.cookies.clear()
    assert app_client.get(path, follow_redirects=False).status_code == 303


def test_menu_and_cookies_belong_to_this_service(app_client):
    page = app_client.get("/").text
    for label in ("Dashboard", "Resumes", "Requirements", "Audit log", "Resume Builder"):
        assert label in page
    assert "app_session" in app_client.cookies and "Ollama" in page


def test_dashboard_reports_a_model_problem_but_health_stays_ok(app_client, world):
    world.model.failure = "model_not_configured"
    assert "OLLAMA_URL" in app_client.get("/").text
    assert app_client.get("/health").status_code == 200


def test_upload_one_and_several(app_client, world):
    one = upload(app_client, ("asha.pdf", pdf(*PYTHON_CV)))
    assert one.status_code == 200 and "asha.pdf" in one.text and "Queued" in one.text and "every 3s" in one.text
    two = upload(app_client, ("a.pdf", pdf("Second resume text here, enough")), ("notes.txt", b"hello"))
    assert "a.pdf" in two.text and "notes.txt: This is not a PDF file." in two.text
    assert len(world.queue.jobs) == 2


def test_upload_with_nothing_chosen_and_too_many(app_client):
    assert "Choose at least one PDF" in post(app_client, "/resumes", {"x": "1"}, files=[("other", ("a", b"", "text/plain"))]).text
    many = upload(app_client, *[(f"{i}.pdf", b"x") for i in range(21)])
    assert "at most 20" in many.text


def test_upload_needs_csrf(app_client):
    response = app_client.post("/resumes", files=[("files", ("a.pdf", b"%PDF-", "application/pdf"))], headers=HTMX)
    assert response.status_code == 403


def test_finished_resume_stops_polling_and_can_be_corrected_and_deleted(app_client, world):
    resume_id = ready_resume(app_client, world)
    page = app_client.get("/resumes").text
    assert "Asha Rao" in page and "Ready" in page and "every 3s" not in page
    assert "candidate_name" in app_client.get(f"/resumes/{resume_id}/edit", headers=HTMX).text
    bad = post(app_client, f"/resumes/{resume_id}", {"candidate_name": "A", "candidate_email": "nope"})
    assert "valid email" in bad.text
    ok = post(app_client, f"/resumes/{resume_id}", {"candidate_name": "<b>New</b>", "candidate_email": ""})
    assert ok.headers["hx-redirect"] == "/resumes?notice=updated"
    assert "<b>New</b>" not in app_client.get("/resumes").text
    assert "No resumes yet" in post(app_client, f"/resumes/{resume_id}/delete").text


def test_requirement_form_validation_and_edit(app_client):
    panel = app_client.get("/requirements/new", headers=HTMX).text
    for name in ("title", "description", "must_have", "nice_to_have", "min_years"):
        assert f'name="{name}"' in panel
    bad = post(app_client, "/requirements", requirement_form(title=""))
    assert "Enter a title" in bad.text and "Python" in bad.text
    requirement_id = new_requirement(app_client)
    assert "Backend developer" in app_client.get(f"/requirements/{requirement_id}/edit", headers=HTMX).text


def test_match_without_resumes_explains_why(app_client):
    requirement_id = new_requirement(app_client)
    assert "Upload at least one resume" in post(app_client, f"/requirements/{requirement_id}/match").text


def test_match_shows_progress_then_ranked_scores(app_client, world):
    ready_resume(app_client, world)
    requirement_id = new_requirement(app_client)
    started = post(app_client, f"/requirements/{requirement_id}/match")
    assert "ui-progress" in started.text and "every 3s" in started.text
    work(app_client, world)
    results = app_client.get(f"/requirements/{requirement_id}/results", headers=HTMX).text
    assert "ui-score" in results and "Asha Rao" in results and "10" in results and "Python services" in results
    assert "every 3s" not in results
    assert "person" in app_client.get(f"/requirements/{requirement_id}/matches").text  # decision disclaimer


def test_cv_flow_to_pdf(app_client, world):
    resume_id = ready_resume(app_client, world)
    requirement_id = new_requirement(app_client)
    response = post(app_client, f"/requirements/{requirement_id}/cv/{resume_id}")
    cv_path = response.headers["hx-redirect"]
    assert "ui-progress" in app_client.get(cv_path).text
    assert app_client.get(f"{cv_path}/pdf").status_code == 409
    work(app_client, world)
    page = app_client.get(cv_path).text
    assert "ui-cv" in page and "Removed" in page and "Rust" in page and "Check the summary" in page
    download = app_client.get(f"{cv_path}/pdf")
    assert download.content.startswith(b"%PDF") and "attachment" in download.headers["content-disposition"]
    assert "asha" in download.headers["content-disposition"].lower()


@pytest.mark.parametrize("path", ["/resumes/{x}/edit", "/requirements/{x}/matches", "/cv/{x}"])
def test_unknown_ids_are_404(app_client, path):
    assert app_client.get(path.format(x="0" * 32)).status_code == 404


def test_a_long_skill_list_is_summarised_in_the_table(app_client):
    post(app_client, "/requirements", requirement_form(must_have="\n".join(f"skill-{i}" for i in range(40))))
    page = app_client.get("/requirements").text
    assert "skill-0, skill-1, skill-2 and 37 more" in page and "skill-39" not in page
