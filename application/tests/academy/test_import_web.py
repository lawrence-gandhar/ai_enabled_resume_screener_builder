"""Import PDF on the course editor, through the real application."""

import asyncio
import re

import pytest
from service_kit.app import build_resources
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.config import load_settings
from app.installed import build_modules, job_handlers, run_job
from app.modules.academy.models import ImportJob
from service_kit.audit.models import AuditEvent
from tests.academy.pdf_fixtures import make_pdf, pages
from tests.academy.conftest import set_status_in_database
from tests.academy.test_courses_web import COURSES, lesson, make, post, sam, switch  # noqa: F401  (fixtures and helpers)
from tests.interview_management.conftest import world  # noqa: F401  (fixture)
from tests.resume_builder.fakes import RecordingQueue
from tests.test_staff_auth import admin, get, web  # noqa: F401  (fixtures)

BODY = "<p>This part of the guide explains the matter at some length for you.</p>"
GUIDE = make_pdf(pages(f"<h1>Basics</h1>{BODY}", f"<h1>Advanced</h1>{BODY}"))


def upload(web, cid, data=GUIDE, name="guide.pdf"):
    return post(web, f"{COURSES}/{cid}/import", files=[("pdf", (name, data, "application/pdf"))])


def get_htmx(web, path):
    return web.get(path, headers={"HX-Request": "true"}, follow_redirects=False)


def run_jobs(web):
    """What the worker does for every queued import, on the same database."""
    url = web.db_url
    engine = create_engine(url)
    with Session(engine) as session:
        ids = [row.id for row in session.scalars(select(ImportJob).where(ImportJob.status == "queued"))]

    async def work():
        settings = load_settings(**web.settings_values)
        resources = build_resources(settings)
        try:
            handlers = job_handlers(build_modules(settings, resources, queue=RecordingQueue()))
            for item in ids:
                await run_job(handlers, "academy.import", item)
        finally:
            await resources.close()

    asyncio.run(work())


@pytest.fixture
def sam_with_values(sam, settings_values):  # noqa: F811
    sam.settings_values = settings_values
    return sam


def test_import_card_shows_for_an_editable_course_only(sam_with_values):
    web = sam_with_values
    cid = make(web)
    page = get(web, f"{COURSES}/{cid}/edit").text
    assert "Import from PDF" in page and f'action="{COURSES}/{cid}/import"' in page
    set_status_in_database(web, cid, "submitted")
    assert "Import from PDF" not in get(web, f"{COURSES}/{cid}/edit").text


def test_upload_queues_the_job_and_shows_progress(sam_with_values):
    web = sam_with_values
    cid = make(web)
    reply = upload(web, cid)
    assert reply.status_code == 303 and "notice=import_started" in reply.headers["location"]
    page = get(web, f"{COURSES}/{cid}/edit?notice=import_started").text
    assert "is being imported" in page and f"{COURSES}/{cid}/import/status" in page


def test_upload_of_a_text_file_is_refused_with_its_message(sam_with_values):
    web = sam_with_values
    cid = make(web)
    page = upload(web, cid, b"hello", "notes.txt")
    assert page.status_code == 200 and "This is not a PDF file." in page.text


def test_status_polls_while_running_and_reports_when_done(sam_with_values):
    web = sam_with_values
    cid = make(web)
    upload(web, cid)
    running = get(web, f"{COURSES}/{cid}/import/status")
    assert running.status_code == 200 and 'hx-trigger="every 3s"' in running.text
    run_jobs(web)
    done = get(web, f"{COURSES}/{cid}/import/status")
    assert "hx-refresh" not in done.headers and "every 3s" not in done.text
    assert get_htmx(web, f"{COURSES}/{cid}/import/status").headers["hx-refresh"] == "true"
    assert "Created 2 lessons" in done.text and "original text" in done.text
    assert "Basics" in get(web, f"{COURSES}/{cid}/edit").text


def test_status_shows_the_failure_message(sam_with_values):
    web = sam_with_values
    cid = make(web)
    upload(web, cid, make_pdf("<p> </p>"))
    run_jobs(web)
    assert "No text found" in get(web, f"{COURSES}/{cid}/import/status").text


def test_someone_elses_course_is_not_found(sam_with_values):
    web = sam_with_values
    cid = make(web)
    switch(web, "kim")
    assert upload(web, cid).status_code == 404
    assert get(web, f"{COURSES}/{cid}/import/status").status_code == 404


def test_import_is_audited(sam_with_values):
    web = sam_with_values
    cid = make(web)
    upload(web, cid)
    with Session(create_engine(web.db_url)) as session:
        actions = list(session.scalars(select(AuditEvent.action)))
    assert "course.import" in actions
