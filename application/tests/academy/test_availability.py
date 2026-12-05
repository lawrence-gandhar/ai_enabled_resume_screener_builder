"""Which courses are open today: the status is in the catalog and today is inside the dates; reviewers read their courses."""

from datetime import date, timedelta

import pytest
from ai_kit.errors import Rejected

from app.modules.academy.models import Course
from tests.academy.conftest import approve, at

TODAY = date(2026, 6, 15)
DAY = timedelta(days=1)


async def approved(s, starts=None, ends=None, resource=""):
    course = (await s.courses.create("a", "Ann", "C", "", s.general)).id
    await s.courses.add_lesson("a", "Ann", course, "L", "n", resource)
    await approve(s, course)
    await s.repository.change(Course, course, starts_on=starts, ends_on=ends)
    return course


def test_a_course_is_in_the_catalog_only_inside_its_window(run):
    async def scenario(s):
        on = at(s, TODAY)
        windows = {"open": (None, None), "starts today": (TODAY, None), "ends today": (None, TODAY),
                   "only today": (TODAY, TODAY), "starts tomorrow": (TODAY + DAY, None),
                   "ended yesterday": (None, TODAY - DAY), "inside": (TODAY - DAY, TODAY + DAY)}
        ids = {}
        for name, (starts, ends) in windows.items():
            ids[name] = await approved(s, starts, ends)
        listed = {c.id for c, _ in await on.courses.catalog("z")}
        assert listed == {ids[n] for n in ("open", "starts today", "ends today", "only today", "inside")}
        for name, course in ids.items():
            assert (await on.courses.view("z", course) is not None) == (course in listed), name
        draft = (await s.courses.create("a", "Ann", "D", "", s.general)).id
        assert await on.courses.view("z", draft) is None  # dates never open a course whose status is not in the catalog

    run(scenario)


def test_enrolment_is_refused_outside_the_window_but_an_enrolled_learner_keeps_reading(run):
    async def scenario(s):
        course = await approved(s, TODAY - DAY, TODAY + DAY)
        early, late = at(s, TODAY - 2 * DAY), at(s, TODAY + 2 * DAY)
        for outside in (early, late):
            with pytest.raises(Rejected) as refused:
                await outside.learning.enrol("b", "Bob", course)
            assert refused.value.code == "not_published"
        assert (await at(s, TODAY).learning.enrol("b", "Bob", course)).course_id == course
        assert (await late.courses.view("b", course)).course.id == course  # enrolled: keeps reading
        assert await late.courses.view("c", course) is None
        assert (await late.learning.enrol("b", "Bob", course)).course_id == course  # already enrolled: nothing to refuse

    run(scenario)


def test_the_resource_of_a_course_outside_its_window_is_not_downloadable_by_others(run):
    async def scenario(s):
        resource = await s.resources.add_file("a", "Ann", "Notes", "", "n.pdf", b"%PDF-1.4 x", 5)
        await approved(s, TODAY - DAY, TODAY + DAY, resource.id)
        assert (await at(s, TODAY).resources.visible("b", resource.id)).id == resource.id
        assert await at(s, TODAY).resources.download("b", resource.id) is not None
        assert await at(s, TODAY + 2 * DAY).resources.visible("b", resource.id) is None
        assert await at(s, TODAY + 2 * DAY).resources.download("b", resource.id) is None
        assert await at(s, TODAY + 2 * DAY).resources.visible("a", resource.id) is not None  # the owner

    run(scenario)


def test_a_reviewer_can_read_the_course_and_download_its_resources_only_while_assigned(run):
    async def scenario(s):
        s.staff.append(("r", "Rae"))
        resource = await s.resources.add_file("a", "Ann", "Notes", "", "n.pdf", b"%PDF-1.4 x", 5)
        course = (await s.courses.create("a", "Ann", "C", "", s.general)).id
        await s.courses.add_lesson("a", "Ann", course, "L", "n", resource.id)
        assert await s.courses.view("r", course) is None and await s.resources.visible("r", resource.id) is None
        await s.reviews.assign("root", course, "r")
        assert (await s.courses.view("r", course)).course.id == course  # a draft, outside any window
        assert await s.resources.download("r", resource.id) is not None
        assert await s.courses.view("z", course) is None and await s.resources.visible("z", resource.id) is None
        await s.reviews.unassign("root", course, "r")
        assert await s.courses.view("r", course) is None and await s.resources.visible("r", resource.id) is None

    run(scenario)
