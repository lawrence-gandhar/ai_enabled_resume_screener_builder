import pytest
from ai_kit.errors import Rejected

from app.modules.academy.models import Course, CourseStatus
from tests.academy.conftest import status_key


async def course_with_lesson(s, owner="a", title="C"):
    made = await s.courses.create(owner, "Ann", title, "", s.general)
    await s.courses.add_lesson(owner, "Ann", made.id, "L", "n", "")
    return made.id


async def add_status(s, **values):
    row = CourseStatus(key=values.pop("key", "custom"), label="Custom", tone="neutral", **values)
    await s.repository.add(row)
    return row


def test_initial_returns_the_one_flagged_status(run):
    async def scenario(s):
        initial = await s.statuses.initial()
        assert (initial.key, initial.is_initial) == ("draft", True)

    run(scenario)


def test_get_unknown_status_raises_lookup_error(run):
    async def scenario(s):
        with pytest.raises(LookupError):
            await s.statuses.get("missing")

    run(scenario)


def test_all_lists_active_statuses_in_sort_order(run):
    async def scenario(s):
        listed = await s.statuses.all()
        assert [x.sort for x in listed] == sorted(x.sort for x in listed)
        assert [x.key for x in listed][0] == "draft" and len(listed) == 7

    run(scenario)


def test_a_deactivated_status_is_not_listed_but_courses_in_it_still_resolve(run):
    async def scenario(s):
        row = await add_status(s, sort=5)
        made = await s.courses.create("a", "Ann", "T", "", s.general)
        await s.repository.change(Course, made.id, status_id=row.id)
        await s.repository.change(CourseStatus, row.id, active=False)
        assert row.id not in [x.id for x in await s.statuses.all()]
        assert (await s.statuses.get(row.id)).key == "custom"
        assert (await s.courses.view("a", made.id)).course.id == made.id

    run(scenario)


def test_new_courses_start_in_the_initial_status(run):
    async def scenario(s):
        made = await s.courses.create("a", "Ann", "T", "", s.general)
        assert made.status_id == (await s.statuses.initial()).id
        assert await status_key(s, made) == "draft"

    run(scenario)


def test_publish_moves_to_the_catalog_status_and_unpublish_back(run):
    async def scenario(s):
        course = await course_with_lesson(s)
        published = await s.courses.publish("a", "Ann", course)
        assert (await s.statuses.get(published.status_id)).in_catalog is True
        back = await s.courses.unpublish("a", "Ann", course)
        assert (await s.statuses.get(back.status_id)).in_catalog is False

    run(scenario)


def test_catalog_uses_the_in_catalog_flag_not_a_name(run):
    async def scenario(s):
        row = await add_status(s, in_catalog=False)
        made = await s.courses.create("a", "Ann", "T", "", s.general)
        await s.repository.change(Course, made.id, status_id=row.id)
        assert await s.courses.catalog("z") == []
        assert await s.courses.view("z", made.id) is None
        await s.repository.change(CourseStatus, row.id, in_catalog=True)
        assert [c.id for c, _ in await s.courses.catalog("z")] == [made.id]
        assert (await s.courses.view("z", made.id)).course.id == made.id
        await s.repository.change(CourseStatus, row.id, in_catalog=False)
        assert await s.courses.catalog("z") == []

    run(scenario)


def test_enrolment_is_refused_for_a_course_whose_status_is_not_in_catalog(run):
    async def scenario(s):
        row = await add_status(s, in_catalog=False)
        course = await course_with_lesson(s)
        await s.courses.publish("a", "Ann", course)
        await s.repository.change(Course, course, status_id=row.id)
        with pytest.raises(Rejected) as error:
            await s.learning.enrol("b", "Bob", course)
        assert error.value.code == "not_published"
        await s.repository.change(CourseStatus, row.id, in_catalog=True)
        assert (await s.learning.enrol("b", "Bob", course)).course_id == course

    run(scenario)


def test_admin_unpublish_locks_and_republish_restores(run):
    async def scenario(s):
        course = await course_with_lesson(s)
        await s.courses.publish("a", "Ann", course)
        done = await s.admin.unpublish("root", course)
        assert (await status_key(s, done), done.locked) == ("unpublished", True)
        assert await s.courses.catalog("z") == []
        back = await s.admin.republish("root", course)
        assert (await status_key(s, back), back.locked) == ("approved", False)
        assert len(await s.courses.catalog("z")) == 1

    run(scenario)
