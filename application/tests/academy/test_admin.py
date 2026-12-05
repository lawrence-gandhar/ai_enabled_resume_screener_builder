from datetime import datetime, timedelta, timezone

from app.modules.academy.models import Rating
from app.module import CourseProgress
from tests.academy.conftest import approve, status_key


async def published(s, owner="a", title="C", lessons=2):
    course = (await s.courses.create(owner, "Ann", title, "", s.general)).id
    for number in range(lessons):
        await s.courses.add_lesson(owner, "Ann", course, f"L{number}", "n", "")
    await approve(s, course)
    return course


def test_courses_lists_every_course_with_author_lessons_learners_and_rating(run):
    async def scenario(s):
        s.staff.append(("a", "Ann"))
        first = await published(s)
        draft = (await s.courses.create("gone", "Gus", "Draft", "", s.general)).id
        await s.learning.enrol("b", "Bob", first)
        await s.learning.enrol("c", "Cy", first)
        await s.learning.unenrol("c", "Cy", first)
        await s.ratings.rate_course("b", "Bob", first, 4, "ok")
        rows = await s.admin.courses()
        assert [r.course.id for r in rows] == [draft, first]
        by_id = {r.course.id: r for r in rows}
        assert (by_id[first].author, by_id[first].lessons, by_id[first].learners) == ("Ann", 2, 1)
        assert (by_id[first].rating.total, by_id[first].rating.count) == (4, 1)
        assert (by_id[draft].author, by_id[draft].lessons, by_id[draft].learners) == ("Former staff member", 0, 0)
        assert by_id[draft].rating.count == 0

    run(scenario)


async def admin_move(s, course, action, feedback=""):
    return await s.reviews.move(course, viewer=None, admin=True, who="root", action=action, feedback=feedback)


def test_the_admin_service_has_no_unpublish_or_republish_of_its_own():
    from app.modules.academy.admin.service import AdminService

    assert not hasattr(AdminService, "unpublish") and not hasattr(AdminService, "republish")


def test_unpublish_through_the_review_moves_leaves_the_catalog_and_republish_returns(run):
    async def scenario(s):
        course = await published(s)
        assert len(await s.courses.catalog("z")) == 1
        done = await admin_move(s, course, "unpublish", "Out of date")
        assert await status_key(s, done) == "unpublished"
        assert await s.courses.catalog("z") == []
        back = await admin_move(s, course, "republish")
        assert await status_key(s, back) == "approved"
        assert len(await s.courses.catalog("z")) == 1

    run(scenario)


def test_an_unpublished_course_keeps_its_enrolled_learners_access(run):
    async def scenario(s):
        course = await published(s)
        await s.learning.enrol("b", "Bob", course)
        await admin_move(s, course, "unpublish", "Out of date")
        assert (await s.courses.view("b", course)).course.id == course
        assert await s.courses.view("z", course) is None

    run(scenario)


def test_detail_shows_learners_with_state_and_progress_including_completed_and_left(run):
    async def scenario(s):
        s.staff.extend([("a", "Ann"), ("b", "Bob"), ("c", "Cy"), ("d", "Di")])
        course = await published(s)
        lessons = [lesson.id for lesson in await s.repository.lessons_of(course)]
        for learner, name in (("b", "Bob"), ("c", "Cy"), ("d", "Di"), ("e", "Ex")):
            await s.learning.enrol(learner, name, course)
        await s.learning.mark("b", course, lessons[0], True)
        for lesson_id in lessons:
            await s.learning.mark("c", course, lesson_id, True)
        await s.learning.unenrol("d", "Di", course)
        detail = await s.admin.detail(course)
        assert (detail.course.id, detail.author, [x.title for x in detail.lessons]) == (course, "Ann", ["L0", "L1"])
        rows = {r.name: (r.state, r.done, r.total) for r in detail.learners}
        assert rows == {"Bob": ("In progress", 1, 2), "Cy": ("Completed", 2, 2), "Di": ("Left", 0, 2),
                        "Former staff member": ("Enrolled", 0, 2)}

    run(scenario)


def test_detail_lists_course_comments_newest_first_with_names_and_former_staff_fallback(run):
    async def scenario(s):
        s.staff.append(("b", "Bob"))
        course = await published(s)
        for learner in ("b", "c"):
            await s.learning.enrol(learner, learner, course)
        await s.ratings.rate_course("b", "Bob", course, 5, "great")
        await s.ratings.rate_course("c", "Cy", course, 2, "poor")
        now = datetime.now(timezone.utc)
        for rater, age in (("b", 2), ("c", 1)):
            rating = await s.repository.rating(rater, "course", course)
            await s.repository.change(Rating, rating.id, updated_at=now - timedelta(hours=age))
        detail = await s.admin.detail(course)
        assert [(c.name, c.stars, c.comment) for c in detail.comments] == [
            ("Former staff member", 2, "poor"), ("Bob", 5, "great")]
        assert detail.rating.count == 2 and detail.comments[0].when is not None

    run(scenario)


def test_detail_for_an_unknown_course_is_none(run):
    async def scenario(s):
        assert await s.admin.detail("nope") is None

    run(scenario)


def test_courses_of_lists_a_learners_enrolments_with_state_author_and_progress(run):
    async def scenario(s):
        s.staff.append(("a", "Ann"))
        first = await published(s, title="First")
        second = await published(s, title="Second", lessons=1)
        await s.learning.enrol("b", "Bob", first)
        await s.learning.enrol("b", "Bob", second)
        await s.learning.unenrol("b", "Bob", first)
        await s.learning.mark("b", second, (await s.repository.lessons_of(second))[0].id, True)
        rows = await s.admin.courses_of("b")
        assert rows == [CourseProgress("Second", "Ann", "Completed", 1, 1), CourseProgress("First", "Ann", "Left", 0, 2)]
        assert await s.admin.courses_of("nobody") == []

    run(scenario)


def test_overview_counts_courses_published_learners_and_completions(run):
    async def scenario(s):
        empty = await s.admin.overview()
        assert (empty.courses, empty.published, empty.learners, empty.completions) == (0, 0, 0, 0)
        course = await published(s, lessons=1)
        await s.courses.create("a", "Ann", "Draft", "", s.general)
        lesson_id = (await s.repository.lessons_of(course))[0].id
        for learner in ("b", "c", "d"):
            await s.learning.enrol(learner, learner, course)
        await s.learning.mark("b", course, lesson_id, True)
        await s.learning.mark("c", course, lesson_id, True)
        await s.learning.unenrol("c", "c", course)
        overview = await s.admin.overview()
        assert (overview.courses, overview.published, overview.learners, overview.completions) == (2, 1, 2, 1)

    run(scenario)


def test_admin_moves_are_audited_with_the_admin_as_actor(run):
    async def scenario(s):
        course = await published(s, title="Title")
        before = len(await s.audit.recent(50))
        await admin_move(s, course, "unpublish", "Out of date")
        await admin_move(s, course, "republish")
        events = [(e.actor, e.action, e.target) for e in await s.audit.recent(50)]
        assert len(events) == before + 2
        assert ("root", "course.unpublish", "Title") in events
        assert ("root", "course.republish", "Title") in events

    run(scenario)


# ---- Course Management: filters, window and delete ----

from datetime import date  # noqa: E402

from ai_kit.errors import Rejected  # noqa: E402
import pytest  # noqa: E402

from app.modules.academy import models as academy_models  # noqa: E402
from app.modules.academy.admin.service import AdminService, CourseFilters  # noqa: E402
from app.modules.academy.errors import admin_message, message  # noqa: E402


async def mixed(s):
    """A published course by Ann, a draft by Bea in another category, and one in review."""
    s.staff.extend([("a", "Ann"), ("b", "Bea")])
    other = academy_models.Category(name="Other")
    await s.repository.add(other)
    live = await published(s, "a", "Python Basics")
    draft = (await s.courses.create("b", "Bea", "Go Intro", "", other.id)).id
    waiting = (await s.courses.create("a", "Ann", "Rust", "", s.general)).id
    await s.courses.add_lesson("a", "Ann", waiting, "L", "n", "")
    await s.reviews.move(waiting, viewer="a", admin=False, who="Ann", action="submit")
    return live, draft, waiting, other.id


def test_filters_each_alone_and_combined(run):
    async def scenario(s):
        live, draft, waiting, other = await mixed(s)

        async def ids(**kw):
            return {r.course.id for r in await s.admin.courses(CourseFilters(**kw))}

        assert await ids() == {live, draft, waiting}
        assert await ids(text="PYTHON") == {live}
        assert await ids(status_id=s.ids["draft"]) == {draft}
        assert await ids(category_id=other) == {draft}
        assert await ids(author_id="a") == {live, waiting}
        assert await ids(waiting=True) == {waiting}
        assert await ids(author_id="a", status_id=s.ids["approved"]) == {live}
        assert await ids(author_id="b", waiting=True) == set()
        assert await ids(status_id="nope") == set() and await ids(category_id="nope") == set()
        assert await ids(author_id="nope") == set()
        by_id = {r.course.id: r for r in await s.admin.courses()}
        assert by_id[draft].category == "Other" and by_id[live].category == "General"

    run(scenario)


def test_window_follows_the_status_flag_and_the_dates_on_the_edge_days(run):
    async def scenario(s):
        live, draft, _, _ = await mixed(s)
        await s.reviews.set_dates("Admin", live, date(2026, 5, 10), date(2026, 5, 20))

        async def window(day, course=live):
            admin = AdminService(s.repository, s.audit, s.exams, s.statuses, s.categories, today=lambda: day)
            return {r.course.id: r.window for r in await admin.courses()}[course]

        assert await window(date(2026, 5, 9)) == "Not started"
        assert await window(date(2026, 5, 10)) == "Open"
        assert await window(date(2026, 5, 20)) == "Open"
        assert await window(date(2026, 5, 21)) == "Ended"
        assert await window(date(2026, 5, 15), draft) == "Not in catalog"

    run(scenario)


def test_delete_refuses_with_learners_and_removes_nothing(run):
    async def scenario(s):
        live, *_ = await mixed(s)
        await s.learning.enrol("c", "Cy", live)
        with pytest.raises(Rejected) as error:
            await s.admin.delete("Admin", live)
        assert error.value.code == "has_learners"
        assert await s.repository.get(academy_models.Course, live) is not None
        assert len(await s.repository.lessons_of(live)) == 2
        assert "unpublish" in admin_message("has_learners").lower()
        assert message("has_learners") == "Learners are enrolled in this course, so it cannot be deleted."

    run(scenario)


def test_delete_removes_the_course_with_its_parts_and_audits_once(run):
    async def scenario(s):
        live, *_ = await mixed(s)
        await s.learning.enrol("c", "Cy", live)
        await s.learning.unenrol("c", "Cy", live)
        await s.ratings.rate_course("c", "Cy", live, 5, "")
        assert await s.admin.delete("Admin", live) is True
        assert await s.repository.get(academy_models.Course, live) is None
        assert await s.repository.lessons_of(live) == []
        assert await s.repository.ratings_for("course", live) == []
        assert await s.repository.enrolments_for_course(live) == []
        events = [(e.actor, e.action, e.target) for e in await s.audit.recent(50) if e.action == "course.delete"]
        assert len(events) == 1 and events[0][0] == "Admin" and "Python Basics" in str(events[0])
        assert await s.admin.delete("Admin", "nope") is False

    run(scenario)
