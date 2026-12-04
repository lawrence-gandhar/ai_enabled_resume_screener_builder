import pytest
from ai_kit.errors import Rejected

from app.modules.academy.errors import message
from app.modules.academy.learning.service import label


async def published(s, lessons=2, owner="a", title="C"):
    """A published course by `owner` with `lessons` lessons; returns (course_id, [lesson ids])."""
    course = (await s.courses.create(owner, "Ann", title, "", s.general)).id
    ids = [(await s.courses.add_lesson(owner, "Ann", course, f"L{i}", "n", "")).id for i in range(lessons)]
    if ids:
        await s.courses.publish(owner, "Ann", course)
    return course, ids


async def code(awaitable):
    with pytest.raises(Rejected) as error:
        await awaitable
    return error.value.code


def test_enrol_creates_an_enrolled_course_listed_in_my_learning(run):
    async def scenario(s):
        course, _ = await published(s)
        made = await s.learning.enrol("b", "Bob", course)
        assert (made.learner_id, made.course_id, made.state) == ("b", course, "enrolled")
        rows = await s.learning.mine("b")
        assert [(r.course.id, r.enrolment.id, r.done, r.total, r.label) for r in rows] == [
            (course, made.id, 0, 2, "Enrolled")]
        assert await s.learning.mine("c") == []
        assert await s.learning.enrol("b", "Bob", "missing") is None

    run(scenario)


def test_enrolling_twice_keeps_one_enrolment(run):
    async def scenario(s):
        course, _ = await published(s)
        first = await s.learning.enrol("b", "Bob", course)
        second = await s.learning.enrol("b", "Bob", course)
        assert first.id == second.id
        assert len(await s.learning.mine("b")) == 1
        assert len(await s.repository.find(type(first))) == 1

    run(scenario)


def test_an_author_cannot_enrol_in_their_own_course_nor_anyone_in_a_draft_or_unpublished_course(run):
    async def scenario(s):
        course, _ = await published(s)
        assert await code(s.learning.enrol("a", "Ann", course)) == "own_course"
        draft = (await s.courses.create("a", "Ann", "D", "", s.general)).id
        assert await code(s.learning.enrol("b", "Bob", draft)) == "not_published"
        await s.courses.unpublish("a", "Ann", course)
        assert await code(s.learning.enrol("b", "Bob", course)) == "not_published"
        assert await s.learning.mine("b") == [] and await s.learning.mine("a") == []

    run(scenario)


def test_start_pause_resume_follow_the_allowed_transitions_only(run):
    async def scenario(s):
        course, _ = await published(s)
        await s.learning.enrol("b", "Bob", course)
        assert await code(s.learning.pause("b", "Bob", course)) == "bad_state"
        assert await code(s.learning.resume("b", "Bob", course)) == "bad_state"
        assert (await s.learning.start("b", "Bob", course)).state == "in_progress"
        assert await code(s.learning.start("b", "Bob", course)) == "bad_state"
        assert await code(s.learning.resume("b", "Bob", course)) == "bad_state"
        assert (await s.learning.pause("b", "Bob", course)).state == "paused"
        assert await code(s.learning.pause("b", "Bob", course)) == "bad_state"
        assert await code(s.learning.start("b", "Bob", course)) == "bad_state"
        assert (await s.learning.resume("b", "Bob", course)).state == "in_progress"

    run(scenario)


def test_marking_a_lesson_starts_the_course_and_is_idempotent_and_undoable(run):
    async def scenario(s):
        course, ids = await published(s)
        await s.learning.enrol("b", "Bob", course)
        assert (await s.learning.mark("b", course, ids[0], True)).state == "in_progress"
        await s.learning.mark("b", course, ids[0], True)
        progress = await s.learning.progress("b", course)
        assert (progress.done_ids, progress.done, progress.total, progress.label) == (
            frozenset({ids[0]}), 1, 2, "In progress")
        await s.learning.mark("b", course, ids[0], False)
        await s.learning.mark("b", course, ids[0], False)
        progress = await s.learning.progress("b", course)
        assert (progress.done_ids, progress.done) == (frozenset(), 0)

    run(scenario)


def test_a_paused_learner_cannot_mark_lessons(run):
    async def scenario(s):
        course, ids = await published(s)
        await s.learning.enrol("b", "Bob", course)
        await s.learning.start("b", "Bob", course)
        await s.learning.pause("b", "Bob", course)
        assert await code(s.learning.mark("b", course, ids[0], True)) == "paused"
        assert (await s.learning.progress("b", course)).done == 0

    run(scenario)


def test_a_lesson_from_another_course_is_refused_for_marking(run):
    async def scenario(s):
        course, _ = await published(s)
        _, other = await published(s, title="D")
        await s.learning.enrol("b", "Bob", course)
        assert await s.learning.mark("b", course, other[0], True) is None
        assert await s.learning.mark("b", course, "missing", True) is None
        assert (await s.learning.progress("b", course)).done == 0
        assert (await s.learning.progress("b", course)).label == "Enrolled"

    run(scenario)


def test_completed_is_derived_when_every_lesson_is_done_and_a_new_lesson_lowers_the_percentage(run):
    async def scenario(s):
        course, ids = await published(s)
        await s.learning.enrol("b", "Bob", course)
        for lesson_id in ids:
            await s.learning.mark("b", course, lesson_id, True)
        progress = await s.learning.progress("b", course)
        assert (progress.done, progress.total, progress.label) == (2, 2, "Completed")
        await s.courses.add_lesson("a", "Ann", course, "L3", "n", "")
        progress = await s.learning.progress("b", course)
        assert (progress.done, progress.total, progress.label) == (2, 3, "In progress")

    run(scenario)


def test_a_completed_course_cannot_be_paused(run):
    async def scenario(s):
        course, ids = await published(s, lessons=1)
        await s.learning.enrol("b", "Bob", course)
        await s.learning.mark("b", course, ids[0], True)
        assert await code(s.learning.pause("b", "Bob", course)) == "bad_state"
        assert (await s.learning.progress("b", course)).enrolment.state == "in_progress"

    run(scenario)


def test_an_empty_course_shows_zero_progress_without_error(run):
    async def scenario(s):
        course, ids = await published(s, lessons=1)
        await s.learning.enrol("b", "Bob", course)
        await s.learning.mark("b", course, ids[0], True)
        await s.courses.unpublish("a", "Ann", course)
        await s.courses.delete_lesson("a", "Ann", course, ids[0])
        progress = await s.learning.progress("b", course)
        assert (progress.done, progress.total, progress.label) == (0, 0, "In progress")
        row = (await s.learning.mine("b"))[0]
        assert (row.done, row.total) == (0, 0)
        assert label("enrolled", 0, 0) == "Enrolled"

    run(scenario)


def test_label_follows_the_state_and_the_derived_completion():
    assert label("enrolled", 0, 3) == "Enrolled"
    assert label("in_progress", 1, 3) == "In progress"
    assert label("in_progress", 3, 3) == "Completed"
    assert label("paused", 3, 3) == "Paused"
    assert label("paused", 1, 3) == "Paused"


def test_unenrol_removes_it_from_my_learning_and_enrolling_again_restores_progress(run):
    async def scenario(s):
        course, ids = await published(s)
        first = await s.learning.enrol("b", "Bob", course)
        await s.learning.mark("b", course, ids[0], True)
        left = await s.learning.unenrol("b", "Bob", course)
        assert left.state == "unenrolled"
        assert await s.learning.mine("b") == [] and await s.learning.progress("b", course) is None
        assert await s.learning.enrolled_course_ids("b") == set()
        assert await s.learning.unenrol("b", "Bob", course) is None
        again = await s.learning.enrol("b", "Bob", course)
        assert again.id == first.id and again.state == "in_progress"
        assert (await s.learning.progress("b", course)).done_ids == frozenset({ids[0]})
        await s.learning.mark("b", course, ids[0], False)
        await s.learning.unenrol("b", "Bob", course)
        assert (await s.learning.enrol("b", "Bob", course)).state == "enrolled"

    run(scenario)


def test_learners_cannot_see_or_change_each_others_enrolments(run):
    async def scenario(s):
        course, ids = await published(s)
        await s.learning.enrol("b", "Bob", course)
        assert await s.learning.progress("c", course) is None
        assert await s.learning.mark("c", course, ids[0], True) is None
        assert await s.learning.start("c", "Cy", course) is None
        assert await s.learning.pause("c", "Cy", course) is None
        assert await s.learning.resume("c", "Cy", course) is None
        assert await s.learning.unenrol("c", "Cy", course) is None
        assert (await s.learning.progress("b", course)).done == 0
        assert (await s.learning.progress("b", course)).enrolment.state == "enrolled"

    run(scenario)


def test_deleting_a_lesson_removes_its_progress(run):
    async def scenario(s):
        course, ids = await published(s)
        enrolment = await s.learning.enrol("b", "Bob", course)
        for lesson_id in ids:
            await s.learning.mark("b", course, lesson_id, True)
        await s.courses.delete_lesson("a", "Ann", course, ids[0])
        assert await s.repository.done_lesson_ids(enrolment.id) == {ids[1]}

    run(scenario)


def test_learner_counts_and_enrolled_ids(run):
    async def scenario(s):
        one, _ = await published(s)
        two, _ = await published(s, title="D")
        await s.learning.enrol("b", "Bob", one)
        await s.learning.enrol("c", "Cy", one)
        await s.learning.enrol("b", "Bob", two)
        await s.learning.unenrol("c", "Cy", one)
        assert await s.learning.learner_counts([one, two, "x"]) == {one: 1, two: 1}
        assert await s.learning.learner_counts([]) == {}
        assert await s.learning.enrolled_course_ids("b") == {one, two}
        assert await s.learning.enrolled_course_ids("c") == set()
        assert await s.repository.has_learners(one) and not await s.repository.has_learners("x")

    run(scenario)


def test_each_change_is_audited_with_the_actor_label(run):
    async def scenario(s):
        course, ids = await published(s)
        await s.learning.enrol("b", "Bob", course)
        await s.learning.start("b", "Bob", course)
        await s.learning.mark("b", course, ids[0], True)
        await s.learning.pause("b", "Bob", course)
        await s.learning.resume("b", "Bob", course)
        await s.learning.unenrol("b", "Bob", course)
        events = [(e.actor, e.action, e.target) for e in await s.audit.recent(20) if e.action.startswith("enrolment.")]
        assert sorted(events) == sorted(("Bob", f"enrolment.{a}", "C") for a in
                                        ("enrol", "start", "pause", "resume", "unenrol"))

    run(scenario)


def test_the_new_codes_have_their_own_messages():
    assert message("own_course") == "You cannot enrol in your own course."
    assert message("not_published") == "This course is not open for enrolment."
    assert message("bad_state") == "That is not possible in the course's current state."
    assert message("paused") == "Resume the course before marking lessons done."
    assert message("has_learners") == "Learners are enrolled in this course. Unpublish it instead."
