"""The batch status on the People and Requirements screens, and Pause, Resume and Retry failed."""

from ai_kit.llm.base import ModelError

from tests.resume_builder.replies import PYTHON_CV, reply
from tests.resume_builder.test_web import (  # noqa: F401  app_client is a fixture
    HTMX, app_client, choose_url, found, headers, post, post_ids, ready_resume, titled, upload, work)
from tests.resume_builder.fakes import pdf


def start(client, name="a.pdf"):
    upload(client, (name, pdf(*PYTHON_CV)))
    post(client, "/people/analyze", {"ids": found(client, name).id})


def latest(client, kind="analyze"):
    batches = client.app.state.resume_builder.batches
    with client.portal() as portal:
        return portal.call(batches.current, kind)


def drain_next(client, world):
    kind, item = world.queue.jobs.pop(0)
    with client.portal() as portal:
        portal.call(client.app.state.resume_builder.run_job, kind, item)


def test_the_people_page_shows_the_batch_with_a_pause_button(app_client, world):
    start(app_client)
    page = app_client.get("/people").text
    assert "Analyzing 1 CV" in page and "0 done" in page
    assert f'hx-post="/batches/{latest(app_client).id}/pause"' in page and "every 3s" in page


def test_pause_then_resume_through_the_buttons(app_client, world):
    start(app_client)
    paused = post(app_client, f"/batches/{latest(app_client).id}/pause", {"back": "/people"})
    assert paused.status_code == 204 and paused.headers["hx-redirect"] == "/people"
    assert latest(app_client).paused and latest(app_client).status == "pending"
    assert "Pausing" in app_client.get("/people").text and "/resume" not in app_client.get("/people").text
    drain_next(app_client, world)  # the queued job stops at the gate
    assert latest(app_client).status == "paused"
    page = app_client.get("/people").text
    assert "Paused" in page and "/resume" in page and "/pause" not in page
    assert not found(app_client, "a.pdf").is_read
    post(app_client, f"/batches/{latest(app_client).id}/resume", {"back": "/people"})
    work(app_client, world)
    assert found(app_client, "a.pdf").is_read and latest(app_client).status == "completed"


def test_retry_failed_reads_only_the_cvs_that_failed(app_client, world):
    def brain(schema, prompt):
        if world.model.failure_on:
            raise ModelError("model_unauthorized")
        return reply(schema, prompt)

    world.model.failure_on = True
    world.model.reply = brain
    start(app_client)
    work(app_client, world)
    page = app_client.get("/people").text
    assert "Failed" in page
    state = latest(app_client)
    assert (state.status, state.failed) == ("failed", 1) and "Retry failed" in page
    world.model.failure_on = False
    post(app_client, f"/batches/{state.id}/retry", {"back": "/people"})
    assert world.queue.jobs == [("batch_retry", state.id)]
    work(app_client, world)
    assert found(app_client, "a.pdf").is_read


def test_an_unknown_batch_is_not_found(app_client):
    for action in ("pause", "resume", "retry"):
        assert post(app_client, f"/batches/{'0' * 32}/{action}", {"back": "/people"}).status_code == 404


def test_the_back_address_must_stay_on_this_site(app_client, world):
    start(app_client)
    for back in ("//evil.example/x", "https://evil.example", ""):
        sent = post(app_client, f"/batches/{latest(app_client).id}/pause", {"back": back})
        assert sent.headers["hx-redirect"] == "/people"


class DenyMatches:
    def allows(self, actor, permission, target):
        return permission != "run_matches"


def test_pausing_a_rating_batch_needs_the_permission_to_rate(app_client, world):
    resume = ready_resume(app_client, world)
    requirement = titled(app_client, "API role", "Builds APIs")
    post_ids(app_client, choose_url(resume), requirement)
    rating = latest(app_client, "rate").id
    analysis = post_batch_for_analysis(app_client, world)
    app_client.app.state.permissions = DenyMatches()
    assert post(app_client, f"/batches/{rating}/pause", {"back": "/people"}).status_code == 403
    assert post(app_client, f"/batches/{analysis}/pause", {"back": "/people"}).status_code == 204


def post_batch_for_analysis(client, world):
    upload(client, ("second.pdf", pdf("Another resume text here, enough")))
    post(client, "/people/analyze", {"ids": found(client, "second.pdf").id})
    return latest(client).id


def test_the_requirement_page_shows_the_rating_batch(app_client, world):
    resume = ready_resume(app_client, world)
    requirement = titled(app_client, "API role", "Builds APIs")
    post_ids(app_client, choose_url(resume), requirement)
    page = app_client.get(f"/requirements/{requirement}/matches").text
    assert "Rating 1 CV" in page and f'hx-post="/batches/{latest(app_client, "rate").id}/pause"' in page
    assert f"/requirements/{requirement}/matches" in page.replace("&#34;", '"').split("hx-vals=")[1]


def test_the_back_address_rejects_backslashes_and_control_characters(app_client, world):
    start(app_client)
    for back in ("/\\evil.example", "/\t/evil.example", "/\n/evil.example", "/ok\r\nSet-Cookie: x=1"):
        sent = post(app_client, f"/batches/{latest(app_client).id}/pause", {"back": back})
        assert sent.headers["hx-redirect"] == "/people", back
    kept = post(app_client, f"/batches/{latest(app_client).id}/pause", {"back": "/people?notice=reading"})
    assert kept.headers["hx-redirect"] == "/people?notice=reading"
