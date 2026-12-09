"""The record of a PDF import and the queries around it."""

from datetime import timedelta

from service_kit.columns import now

from app.modules.academy.models import ImportJob
from tests.academy.conftest import add_page


def job(course_id, status="queued", **values) -> ImportJob:
    return ImportJob(course_id=course_id, owner_id="a", filename="guide.pdf", status=status, **values)


def test_latest_import_is_the_newest(run):
    async def scenario(s):
        course = await s.courses.create("a", "Ann", "T", "d", s.general)
        assert await s.repository.latest_import(course.id) is None
        first, second = job(course.id, "done"), job(course.id)
        await s.repository.add(first)
        await s.repository.change(ImportJob, first.id, updated_at=now() - timedelta(minutes=5))
        await s.repository.add(second)
        assert (await s.repository.latest_import(course.id)).id == second.id

    run(scenario)


def test_running_import_ignores_finished_and_stale(run):
    async def scenario(s):
        course = await s.courses.create("a", "Ann", "T", "d", s.general)
        done, stale = job(course.id, "done"), job(course.id, "processing")
        await s.repository.add(done, stale)
        await s.repository.change(ImportJob, stale.id, updated_at=now() - timedelta(hours=2))
        assert await s.repository.running_import(course.id) is None
        fresh = job(course.id)
        await s.repository.add(fresh)
        assert (await s.repository.running_import(course.id)).id == fresh.id

    run(scenario)


def test_deleting_a_course_deletes_its_imports(run):
    async def scenario(s):
        course = await s.courses.create("a", "Ann", "T", "d", s.general)
        await add_page(s, "a", "Ann", course.id, "L")
        await s.repository.add(job(course.id, "done"))
        await s.courses.delete("a", "Ann", course.id)
        assert await s.repository.latest_import(course.id) is None

    run(scenario)
