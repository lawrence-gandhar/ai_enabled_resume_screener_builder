import pytest
from ai_kit.errors import Rejected

from app.modules.academy.errors import message
from app.modules.academy.models import Course
from tests.academy.conftest import approve, status_key, unpublish

PDF = b"%PDF-1.4 x"


async def lesson(s, course_id, title, owner="a", note="n", resource_id=""):
    return await s.courses.add_lesson(owner, "Ann", course_id, title, note, resource_id)


async def titles(s, course_id, owner="a"):
    view = await s.courses.view(owner, course_id)
    return [item.lesson.title for item in view.lessons]


async def positions(s, course_id):
    return [item.position for item in await s.repository.lessons_of(course_id)]


def test_create_makes_a_draft_the_author_can_view_and_nobody_else_can(run):
    async def scenario(s):
        made = await s.courses.create("a", "Ann", "  Python  ", " intro ", s.general)
        assert (made.owner_id, made.title, made.description, await status_key(s, made)) == ("a", "Python", "intro", "draft")
        view = await s.courses.view("a", made.id)
        assert view.course.id == made.id and view.lessons == []
        assert await s.courses.view("b", made.id) is None
        assert await s.courses.view("a", "missing") is None
        assert [c.id for c, _ in await s.courses.mine("a")] == [made.id]
        assert await s.courses.mine("b") == []

    run(scenario)


def test_create_refuses_an_empty_title(run):
    async def scenario(s):
        with pytest.raises(Rejected) as error:
            await s.courses.create("a", "Ann", "   ", "d", s.general)
        assert error.value.code == "bad_course_title"
        assert await s.courses.mine("a") == []

    run(scenario)


def test_only_the_author_can_update_or_delete(run):
    async def scenario(s):
        made = await s.courses.create("a", "Ann", "T", "d", s.general)
        await lesson(s, made.id, "L1")
        assert await s.courses.update("b", "Bob", made.id, "X", "x", s.general) is None
        assert await s.courses.delete("b", "Bob", made.id) is False
        kept = (await s.courses.view("a", made.id)).course
        assert (kept.title, kept.description, await status_key(s, kept)) == ("T", "d", "draft")
        changed = await s.courses.update("a", "Ann", made.id, "T2", "d2", s.general)
        assert (changed.title, changed.description) == ("T2", "d2")
        assert await s.courses.delete("a", "Ann", made.id) is True
        assert await s.courses.view("a", made.id) is None

    run(scenario)


def test_lessons_keep_their_order_through_add_delete_and_move(run):
    async def scenario(s):
        made = (await s.courses.create("a", "Ann", "T", "", s.general)).id
        first, second, third = [await lesson(s, made, name) for name in ("one", "two", "three")]
        assert await titles(s, made) == ["one", "two", "three"] and await positions(s, made) == [0, 1, 2]
        assert await s.courses.move_lesson("a", "Ann", made, third.id, "up") is True
        assert await titles(s, made) == ["one", "three", "two"]
        assert await s.courses.delete_lesson("a", "Ann", made, first.id) is True
        assert await titles(s, made) == ["three", "two"] and await positions(s, made) == [0, 1]
        assert await s.courses.move_lesson("a", "Ann", made, third.id, "down") is True
        assert await titles(s, made) == ["two", "three"]
        added = await lesson(s, made, "four")
        assert added.position == 2

    run(scenario)


def test_moving_the_first_lesson_up_or_the_last_down_changes_nothing(run):
    async def scenario(s):
        made = (await s.courses.create("a", "Ann", "T", "", s.general)).id
        first, last = await lesson(s, made, "one"), await lesson(s, made, "two")
        assert await s.courses.move_lesson("a", "Ann", made, first.id, "up") is True
        assert await s.courses.move_lesson("a", "Ann", made, last.id, "down") is True
        assert await titles(s, made) == ["one", "two"] and await positions(s, made) == [0, 1]

    run(scenario)


def test_a_lesson_needs_a_title_and_a_note_or_a_resource(run):
    async def scenario(s):
        made = (await s.courses.create("a", "Ann", "T", "", s.general)).id
        link = await s.resources.add_link("a", "Ann", "Site", "", "https://x.org")
        for title, note, resource in (("", "n", ""), ("  ", "", link.id), ("T", "  ", "")):
            with pytest.raises(Rejected) as error:
                await s.courses.add_lesson("a", "Ann", made, title, note, resource)
            assert error.value.code == "bad_lesson"
        ok = await lesson(s, made, "Only note", note="hello")
        with pytest.raises(Rejected) as error:
            await s.courses.update_lesson("a", "Ann", made, ok.id, "Only note", "", "")
        assert error.value.code == "bad_lesson"
        only_resource = await s.courses.add_lesson("a", "Ann", made, "Res", "", link.id)
        assert (only_resource.note, only_resource.resource_id) == ("", link.id)
        assert await titles(s, made) == ["Only note", "Res"]

    run(scenario)


def test_a_lesson_refuses_a_resource_that_belongs_to_someone_else(run):
    async def scenario(s):
        made = (await s.courses.create("a", "Ann", "T", "", s.general)).id
        theirs = await s.resources.add_link("b", "Bob", "Site", "", "https://x.org")
        await s.resources.update("b", "Bob", theirs.id, "Site", "", "https://x.org", True)
        mine = await lesson(s, made, "ok")
        for call in (lambda: s.courses.add_lesson("a", "Ann", made, "T", "n", theirs.id),
                     lambda: s.courses.update_lesson("a", "Ann", made, mine.id, "T", "n", theirs.id),
                     lambda: s.courses.add_lesson("a", "Ann", made, "T", "n", "missing")):
            with pytest.raises(Rejected) as error:
                await call()
            assert error.value.code == "bad_resource"
        assert await titles(s, made) == ["ok"]

    run(scenario)


def test_a_lesson_accepts_the_authors_own_file_and_link_resources(run):
    async def scenario(s):
        made = (await s.courses.create("a", "Ann", "T", "", s.general)).id
        file = await s.resources.add_file("a", "Ann", "F", "", "f.pdf", PDF, 5)
        link = await s.resources.add_link("a", "Ann", "L", "", "https://x.org")
        one = await lesson(s, made, "file", note="", resource_id=file.id)
        two = await lesson(s, made, "link", note="", resource_id=link.id)
        view = await s.courses.view("a", made)
        assert [(item.lesson.id, item.resource.id) for item in view.lessons] == [(one.id, file.id), (two.id, link.id)]
        await lesson(s, made, "plain")
        assert (await s.courses.view("a", made)).lessons[2].resource is None

    run(scenario)


def test_a_lesson_id_from_another_course_is_not_found(run):
    async def scenario(s):
        mine = (await s.courses.create("a", "Ann", "T", "", s.general)).id
        other = (await s.courses.create("a", "Ann", "U", "", s.general)).id
        foreign = await lesson(s, other, "x")
        assert await s.courses.update_lesson("a", "Ann", mine, foreign.id, "Y", "n", "") is None
        assert await s.courses.delete_lesson("a", "Ann", mine, foreign.id) is False
        assert await s.courses.move_lesson("a", "Ann", mine, foreign.id, "up") is False
        assert await s.courses.add_lesson("b", "Bob", other, "Z", "n", "") is None
        assert await titles(s, other) == ["x"]

    run(scenario)


def test_submitting_needs_a_lesson_and_the_last_lesson_of_an_approved_course_stays(run):
    async def scenario(s):
        made = (await s.courses.create("a", "Ann", "T", "", s.general)).id
        with pytest.raises(Rejected) as empty:
            await approve(s, made)
        assert empty.value.code == "no_lessons"
        only = await lesson(s, made, "one")
        await approve(s, made)
        with pytest.raises(Rejected) as last:
            await s.courses.delete_lesson("a", "Ann", made, only.id)
        assert last.value.code == "last_lesson"
        assert await titles(s, made) == ["one"]
        extra = await lesson(s, made, "two")
        assert await s.courses.delete_lesson("a", "Ann", made, extra.id) is True

    run(scenario)


def test_catalog_lists_only_published_courses_of_other_people_with_lesson_counts(run):
    async def scenario(s):
        live = (await s.courses.create("a", "Ann", "Live", "d", s.general)).id
        await lesson(s, live, "one")
        await lesson(s, live, "two")
        await approve(s, live)
        await s.courses.create("a", "Ann", "Draft", "", s.general)
        newer = (await s.courses.create("c", "Cy", "Newer", "", s.general)).id
        await lesson(s, newer, "x", owner="c")
        await approve(s, newer)
        assert [(c.id, n) for c, n in await s.courses.catalog("b")] == [(newer, 1), (live, 2)]
        assert [c.id for c, _ in await s.courses.catalog("a")] == [newer]
        assert [(c.title, n) for c, n in await s.courses.mine("a")] == [("Draft", 0), ("Live", 2)]
        assert (await s.courses.view("b", live)).course.title == "Live"

    run(scenario)


def test_unpublishing_takes_a_course_out_of_the_catalog_and_hides_it_again(run):
    async def scenario(s):
        made = (await s.courses.create("a", "Ann", "T", "", s.general)).id
        await lesson(s, made, "one")
        await approve(s, made)
        assert await s.courses.view("b", made) is not None
        await unpublish(s, made)
        assert await s.courses.catalog("b") == [] and await s.courses.view("b", made) is None

    run(scenario)


def test_deleting_a_course_deletes_its_lessons(run):
    async def scenario(s):
        made = (await s.courses.create("a", "Ann", "T", "", s.general)).id
        other = (await s.courses.create("a", "Ann", "U", "", s.general)).id
        await lesson(s, made, "one")
        await lesson(s, other, "keep")
        await s.courses.delete("a", "Ann", made)
        assert await s.repository.lessons_of(made) == []
        assert len(await s.repository.lessons_of(other)) == 1

    run(scenario)


def test_each_change_is_audited_with_the_actor_label(run):
    async def scenario(s):
        made = (await s.courses.create("a", "Ann", "T", "", s.general)).id
        await s.courses.update("a", "Ann", made, "T2", "", s.general)
        added = await lesson(s, made, "one")
        await s.courses.update_lesson("a", "Ann", made, added.id, "one", "n2", "")
        await lesson(s, made, "two")
        await s.courses.move_lesson("a", "Ann", made, added.id, "down")
        await approve(s, made)
        await unpublish(s, made)
        await s.courses.delete_lesson("a", "Ann", made, added.id)
        await s.courses.delete("a", "Ann", made)
        events = [(e.actor, e.action) for e in await s.audit.recent(20)]
        assert sorted(events) == sorted([("Ann", "course.create"), ("Ann", "course.update")]
                                        + [("Ann", "lesson.change")] * 5
                                        + [("author", "course.submit"), ("Admin", "course.approve"), ("Admin", "course.unpublish"),
                                           ("Ann", "course.delete")])

    run(scenario)


def test_the_new_codes_have_their_own_messages():
    assert message("in_use") == "This resource is used in a lesson. Remove it from the lesson first."
    assert message("no_lessons") == "Add at least one lesson before submitting for review."
    assert message("bad_course_title") == "Give the course a title."


def test_an_enrolled_learner_can_still_view_an_unpublished_course_until_they_leave(run):
    async def scenario(s):
        made = (await s.courses.create("a", "Ann", "T", "", s.general)).id
        await lesson(s, made, "L1")
        await approve(s, made)
        await s.learning.enrol("b", "Bob", made)
        await unpublish(s, made)
        assert (await s.courses.view("b", made)).course.id == made
        assert await s.courses.view("c", made) is None
        await s.learning.unenrol("b", "Bob", made)
        assert await s.courses.view("b", made) is None

    run(scenario)


def test_a_course_with_learners_cannot_be_deleted_and_can_once_they_leave(run):
    async def scenario(s):
        made = (await s.courses.create("a", "Ann", "T", "", s.general)).id
        added = await lesson(s, made, "L1")
        await approve(s, made)
        enrolment = await s.learning.enrol("b", "Bob", made)
        await s.learning.mark("b", made, added.id, True)
        with pytest.raises(Rejected) as in_catalog:
            await s.courses.delete("a", "Ann", made)
        assert in_catalog.value.code == "not_editable"
        await unpublish(s, made)
        with pytest.raises(Rejected) as error:
            await s.courses.delete("a", "Ann", made)
        assert error.value.code == "has_learners"
        assert await s.courses.delete("b", "Bob", made) is False
        assert (await s.courses.view("a", made)) is not None
        assert await s.repository.done_lesson_ids(enrolment.id) == {added.id}
        await s.learning.unenrol("b", "Bob", made)
        assert await s.courses.delete("a", "Ann", made) is True
        assert await s.repository.enrolment("b", made) is None
        assert await s.repository.done_lesson_ids(enrolment.id) == set()

    run(scenario)


async def move(s, course, action, *, admin=False, viewer=None, feedback=""):
    return await s.reviews.move(course, viewer=viewer, admin=admin, who="x", action=action, feedback=feedback)


async def in_status(s, course, key):
    """Put a course in the named status directly, for tests of what each status allows."""
    await s.repository.change(Course, course, status_id=s.ids[key])


def test_editing_needs_author_can_edit_on_the_status(run):
    async def scenario(s):
        made = (await s.courses.create("a", "Ann", "T", "", s.general)).id
        first = await lesson(s, made, "one")
        second = await lesson(s, made, "two")
        for key in ("submitted", "in_review"):
            await in_status(s, made, key)
            calls = (s.courses.update("a", "Ann", made, "X", "", s.general),
                     s.courses.add_lesson("a", "Ann", made, "n", "n", ""),
                     s.courses.update_lesson("a", "Ann", made, first.id, "n", "n", ""),
                     s.courses.delete_lesson("a", "Ann", made, first.id),
                     s.courses.move_lesson("a", "Ann", made, first.id, "down"))
            for call in calls:
                with pytest.raises(Rejected) as refused:
                    await call
                assert refused.value.code == "not_editable"
            assert await titles(s, made) == ["one", "two"]
        for key in ("draft", "changes_requested", "approved"):
            await in_status(s, made, key)
            assert (await s.courses.update("a", "Ann", made, "X", "", s.general)).title == "X"
            added = await s.courses.add_lesson("a", "Ann", made, "n", "n", "")
            assert (await s.courses.update_lesson("a", "Ann", made, first.id, "one", "n2", "")).note == "n2"
            assert await s.courses.move_lesson("a", "Ann", made, first.id, "down") is True
            assert await s.courses.delete_lesson("a", "Ann", made, added.id) is True
        assert second.id and await s.courses.update("b", "Bob", made, "Y", "", s.general) is None

    run(scenario)


def test_author_delete_needs_an_editable_non_catalog_course_with_no_learners(run):
    async def scenario(s):
        made = (await s.courses.create("a", "Ann", "T", "", s.general)).id
        await lesson(s, made, "one")
        for key in ("submitted", "in_review", "approved"):  # not editable, or in the catalog
            await in_status(s, made, key)
            with pytest.raises(Rejected) as refused:
                await s.courses.delete("a", "Ann", made)
            assert refused.value.code == "not_editable"
        await in_status(s, made, "approved")
        await s.learning.enrol("b", "Bob", made)
        await in_status(s, made, "unpublished")
        with pytest.raises(Rejected) as learners:
            await s.courses.delete("a", "Ann", made)
        assert learners.value.code == "has_learners"
        await s.learning.unenrol("b", "Bob", made)
        assert await s.courses.delete("a", "Ann", made) is True
        draft = (await s.courses.create("a", "Ann", "D", "", s.general)).id
        assert await s.courses.delete("a", "Ann", draft) is True

    run(scenario)


def test_publish_and_unpublish_no_longer_exist():
    from app.modules.academy.courses.service import CourseService

    assert not hasattr(CourseService, "publish") and not hasattr(CourseService, "unpublish")
