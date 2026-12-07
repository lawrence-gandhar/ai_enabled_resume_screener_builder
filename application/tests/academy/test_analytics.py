from datetime import date, datetime, timedelta

from sqlalchemy import update

from app.modules.academy.admin.analytics import review_durations, week_starts
from app.modules.academy.models import Course, ReviewEvent
from tests.academy.conftest import add_page, approve

TODAY = date(2026, 12, 5)  # a Saturday; its Monday is 30 Nov


async def made(s, owner="a", title="C", lessons=1, category=None):
    course = (await s.courses.create(owner, "Ann", title, "", category or s.general)).id
    for number in range(lessons):
        await add_page(s, owner, "Ann", course, f"L{number}", "n", "")
    return course


async def set_created(s, course_id, when):
    async with s.repository._sessions.begin() as session:
        await session.execute(update(Course).where(Course.id == course_id).values(created_at=when))


async def event(s, course_id, actor, from_key, to_key, when):
    await s.repository.add(ReviewEvent(course_id=course_id, actor_id=actor, action="x", from_status_id=s.ids[from_key],
                                       to_status_id=s.ids[to_key], created_at=when))


def test_an_empty_installation_reports_zeros(run):
    async def scenario(s):
        report = await s.analytics(TODAY).report()
        assert (report.courses, report.in_catalog, report.waiting, report.learners, report.completions) == (0,) * 5
        assert report.average_review is None and report.top == [] and report.by_category == []
        assert len(report.weekly) == 8 and all(w.value == 0 for w in report.weekly)
        assert len(report.by_status) == len(s.ids) and all(c.value == 0 for c in report.by_status)

    run(scenario)


def test_weeks_end_with_the_current_monday():
    weeks = week_starts(TODAY)
    assert weeks[-1] == date(2026, 11, 30) and weeks[0] == date(2026, 10, 12) and len(weeks) == 8


def test_counts_by_status_and_category_with_flags(run):
    async def scenario(s):
        await made(s, title="Draft")
        waiting = await made(s, title="W")
        await s.reviews.move(waiting, viewer="a", admin=False, who="a", action="submit")
        live = await made(s, title="L")
        await approve(s, live)
        other = (await s.category_admin.add("root", "Alpha")).id
        await s.repository.change(Course, live, category_id=other)
        report = await s.analytics(TODAY).report()
        assert (report.courses, report.in_catalog, report.waiting) == (3, 1, 1)
        assert sorted(c.value for c in report.by_status) == [0] * (len(s.ids) - 3) + [1, 1, 1]
        assert [(c.label, c.value) for c in report.by_category] == [("General", 2), ("Alpha", 1)]

    run(scenario)


def test_weekly_buckets_use_created_at(run):
    async def scenario(s):
        now = await made(s, title="Now")
        old = await made(s, title="Old")
        await set_created(s, now, datetime(2026, 12, 1, 9))
        await set_created(s, old, datetime(2026, 10, 1, 9))  # nine weeks before
        weekly = (await s.analytics(TODAY).report()).weekly
        assert weekly[-1].label == "30 Nov" and weekly[-1].value == 1
        assert sum(w.value for w in weekly) == 1

    run(scenario)


def test_average_review_is_the_mean_of_reviewed_courses(run):
    async def scenario(s):
        base = datetime(2026, 12, 1, 8)
        for hours in (2, 4):
            course = await made(s, title=f"R{hours}")
            await event(s, course, "a", "draft", "in_review", base)
            await event(s, course, "admin", "in_review", "approved", base + timedelta(hours=hours))
        assert (await s.analytics(TODAY).report()).average_review == timedelta(hours=3)

    run(scenario)


def test_a_withdrawal_by_the_author_is_not_a_review(run):
    async def scenario(s):
        course = await made(s)
        base = datetime(2026, 12, 1, 8)
        await event(s, course, "a", "draft", "in_review", base)
        await event(s, course, "a", "in_review", "draft", base + timedelta(hours=1))
        assert (await s.analytics(TODAY).report()).average_review is None

    run(scenario)


def test_a_course_still_in_review_is_excluded(run):
    async def scenario(s):
        done, open_ = await made(s, title="D"), await made(s, title="O")
        base = datetime(2026, 12, 1, 8)
        await event(s, done, "a", "draft", "in_review", base)
        await event(s, done, "admin", "in_review", "approved", base + timedelta(hours=2))
        await event(s, open_, "a", "draft", "in_review", base)
        assert (await s.analytics(TODAY).report()).average_review == timedelta(hours=2)

    run(scenario)


def test_review_durations_ignore_the_owner_and_restart_on_resubmission():
    def ev(actor, source, target, hour):
        return ReviewEvent(course_id="c", actor_id=actor, action="x", from_status_id=source, to_status_id=target,
                           created_at=datetime(2026, 1, 1, hour))

    events = [ev("o", "d", "w", 0), ev("o", "w", "d", 1), ev("o", "d", "w", 5), ev("admin", "w", "d", 8)]
    assert review_durations(events, "o", {"w"}) == [timedelta(hours=3)]
    assert review_durations([], "o", {"w"}) == []


def test_top_courses_by_learners_capped_at_five_with_completions(run):
    async def scenario(s):
        ids = []
        for number in range(6):
            course = await made(s, title=f"T{number}")
            await approve(s, course)
            ids.append(course)
        for number, course in enumerate(ids):  # T0 gets 1 learner ... T5 gets 6; T0 is cut
            for learner in range(number + 1):
                await s.learning.enrol(f"l{learner}", "N", course)
        await s.learning.enrol("gone", "G", ids[0])
        await s.learning.unenrol("gone", "G", ids[0])
        lesson = (await s.repository.lessons_of(ids[5]))[0].id
        await s.learning.mark("l0", ids[5], lesson, True)
        report = await s.analytics(TODAY).report()
        assert [t.title for t in report.top] == ["T5", "T4", "T3", "T2", "T1"]
        assert report.top[0].learners == 6 and report.learners == 21 and report.completions == 1
        assert report.top[0].completions == 1 and report.top[1].completions == 0

    run(scenario)


def test_unknown_and_empty_categories_merge_into_one_no_category_row(run):
    async def scenario(s):
        for title, category in (("A", "gone-1"), ("B", "gone-2"), ("C", "")):
            course = await made(s, title=title)
            await s.repository.change(Course, course, category_id=category)
        report = await s.analytics(TODAY).report()
        assert [(c.label, c.value) for c in report.by_category] == [("No category", 3)]

    run(scenario)
