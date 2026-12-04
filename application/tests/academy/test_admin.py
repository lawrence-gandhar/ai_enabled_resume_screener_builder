from datetime import datetime, timedelta, timezone

from app.modules.academy.models import Course, Rating
from app.module import CourseProgress
from tests.academy.conftest import status_key


async def published(s, owner="a", title="C", lessons=2):
    course = (await s.courses.create(owner, "Ann", title, "", s.general)).id
    for number in range(lessons):
        await s.courses.add_lesson(owner, "Ann", course, f"L{number}", "n", "")
    await s.courses.publish(owner, "Ann", course)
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


def test_unpublish_hides_the_course_and_locks_it_and_republish_restores_it(run):
    async def scenario(s):
        course = await published(s)
        assert len(await s.courses.catalog("z")) == 1
        done = await s.admin.unpublish("root", course)
        assert (await status_key(s, done), done.locked) == ("unpublished", True)
        assert await s.courses.catalog("z") == []
        back = await s.admin.republish("root", course)
        assert (await status_key(s, back), back.locked) == ("approved", False)
        assert len(await s.courses.catalog("z")) == 1

    run(scenario)


def test_unpublish_and_republish_are_idempotent_and_unknown_ids_give_none(run):
    async def scenario(s):
        course = await published(s)
        await s.admin.unpublish("root", course)
        again = await s.admin.unpublish("root", course)
        assert (await status_key(s, again), again.locked) == ("unpublished", True)
        await s.admin.republish("root", course)
        again = await s.admin.republish("root", course)
        assert (await status_key(s, again), again.locked) == ("approved", False)
        assert await s.admin.unpublish("root", "nope") is None
        assert await s.admin.republish("root", "nope") is None

    run(scenario)


def test_an_unpublished_course_keeps_its_enrolled_learners_access(run):
    async def scenario(s):
        course = await published(s)
        await s.learning.enrol("b", "Bob", course)
        await s.admin.unpublish("root", course)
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


def test_admin_actions_are_audited_with_the_admin_as_actor(run):
    async def scenario(s):
        course = await published(s, title="Title")
        before = len(await s.audit.recent(50))
        await s.admin.unpublish("root", course)
        await s.admin.republish("root", course)
        events = [(e.actor, e.action, e.target) for e in await s.audit.recent(50)]
        assert len(events) == before + 2
        assert ("root", "course.admin_unpublish", "Title") in events
        assert ("root", "course.admin_republish", "Title") in events

    run(scenario)


def test_unpublish_and_republish_leave_a_course_in_the_wrong_state_alone(run):
    async def scenario(s):
        draft = (await s.courses.create("a", "Ann", "Plain", "", s.general)).id
        same = await s.admin.unpublish("root", draft)
        assert (await status_key(s, same), same.locked) == ("draft", False)
        same = await s.admin.republish("root", draft)  # no lessons: must not bypass the author's check
        assert (await status_key(s, same), same.locked) == ("draft", False)
        live = await published(s)
        same = await s.admin.republish("root", live)
        assert (await status_key(s, same), same.locked) == ("approved", False)
        await s.admin.unpublish("root", live)
        await s.admin.unpublish("root", live)
        events = [(e.action, e.target) for e in await s.audit.recent(50) if e.action.startswith("course.admin")]
        assert events == [("course.admin_unpublish", "C")]

    run(scenario)
