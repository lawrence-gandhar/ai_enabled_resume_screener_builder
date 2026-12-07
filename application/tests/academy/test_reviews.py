from datetime import date

import pytest
from ai_kit.errors import Rejected

from app.modules.academy.models import Course, CourseReviewer, ReviewEvent
from tests.academy.conftest import add_page, status_key


async def make(s, status="draft", lessons=1, owner="a"):
    course = await s.courses.create(owner, "Ann", "C", "", s.general)
    for _ in range(lessons):
        await add_page(s, owner, "Ann", course.id, "L", "n", "")
    if status != "draft":
        await s.repository.change(Course, course.id, status_id=s.ids[status])
    return course.id


async def assigned(s, status, reviewer="r"):
    course_id = await make(s, status)
    s.staff.extend([("a", "Ann"), (reviewer, "Rae")])
    await s.reviews.assign("Admin", course_id, reviewer)
    return course_id


async def key_of(s, course_id):
    return await status_key(s, await s.repository.get(Course, course_id))


async def reviewer_move(s, course_id, action, feedback="", viewer="r"):
    return await s.reviews.move(course_id, viewer=viewer, admin=False, who="Rae", action=action, feedback=feedback)


def test_author_can_submit_a_draft_with_lessons_and_it_becomes_submitted(run):
    async def scenario(s):
        course_id = await make(s)
        moved = await s.reviews.move(course_id, viewer="a", admin=False, who="Ann", action="submit")
        assert await status_key(s, moved) == "submitted"

    run(scenario)


def test_submit_without_lessons_is_refused(run):
    async def scenario(s):
        course_id = await make(s, lessons=0)
        with pytest.raises(Rejected) as error:
            await s.reviews.move(course_id, viewer="a", admin=False, who="Ann", action="submit")
        assert error.value.code == "no_lessons"
        assert await key_of(s, course_id) == "draft"

    run(scenario)


def test_submit_from_approved_is_refused_and_writes_no_event(run):
    async def scenario(s):
        course_id = await make(s, "approved")
        with pytest.raises(Rejected) as error:
            await s.reviews.move(course_id, viewer="a", admin=False, who="Ann", action="submit")
        assert error.value.code == "bad_action"
        assert await s.repository.events_of(course_id) == []

    run(scenario)


def test_withdraw_returns_a_submission_to_draft(run):
    async def scenario(s):
        course_id = await make(s, "submitted")
        await s.reviews.move(course_id, viewer="a", admin=False, who="Ann", action="withdraw")
        assert await key_of(s, course_id) == "draft"

    run(scenario)


def test_reviewer_moves_follow_the_transition_rows_start_review_approve_request_changes_hold_resume(run):
    async def scenario(s):
        course_id = await assigned(s, "submitted")
        await reviewer_move(s, course_id, "start_review")
        assert await key_of(s, course_id) == "in_review"
        await reviewer_move(s, course_id, "hold", "later")
        assert await key_of(s, course_id) == "on_hold"
        await reviewer_move(s, course_id, "resume_review")
        assert await key_of(s, course_id) == "in_review"
        await reviewer_move(s, course_id, "request_changes", "fix it")
        assert await key_of(s, course_id) == "changes_requested"
        other = await assigned(s, "in_review")
        await reviewer_move(s, other, "approve")
        assert await key_of(s, other) == "approved"

    run(scenario)


def test_request_changes_and_hold_need_feedback_and_whitespace_does_not_count(run):
    async def scenario(s):
        course_id = await assigned(s, "submitted")
        for action in ("request_changes", "hold"):
            for feedback in ("", "   \n"):
                with pytest.raises(Rejected) as error:
                    await reviewer_move(s, course_id, action, feedback)
                assert error.value.code == "needs_feedback"
        assert await key_of(s, course_id) == "submitted"
        await reviewer_move(s, course_id, "request_changes", "  fix  ")
        assert (await s.repository.events_of(course_id))[0].feedback == "fix"

    run(scenario)


def test_a_staff_member_who_is_not_assigned_cannot_review(run):
    async def scenario(s):
        course_id = await make(s, "submitted")
        with pytest.raises(Rejected) as error:
            await reviewer_move(s, course_id, "start_review", viewer="stranger")
        assert error.value.code == "bad_action"

    run(scenario)


def test_the_author_cannot_use_reviewer_moves_on_their_own_course(run):
    async def scenario(s):
        course_id = await make(s, "submitted")
        await s.repository.add_reviewer(course_id, "a")
        assert await s.reviews.roles(await s.repository.get(Course, course_id), "a", False) == {"author"}
        with pytest.raises(Rejected) as error:
            await s.reviews.move(course_id, viewer="a", admin=False, who="Ann", action="approve")
        assert error.value.code == "bad_action"

    run(scenario)


def test_admin_acts_with_admin_and_reviewer_roles_on_any_course(run):
    async def scenario(s):
        course_id = await make(s, "submitted")
        course = await s.repository.get(Course, course_id)
        assert await s.reviews.roles(course, None, True) == {"admin", "reviewer"}
        await s.reviews.move(course_id, viewer=None, admin=True, who="Admin", action="approve")
        await s.reviews.move(course_id, viewer=None, admin=True, who="Admin", action="unpublish", feedback="bad")
        assert await key_of(s, course_id) == "unpublished"
        await s.reviews.move(course_id, viewer=None, admin=True, who="Admin", action="republish")
        assert await key_of(s, course_id) == "approved"
        assert {e.actor_id for e in await s.repository.events_of(course_id)} == {"admin"}

    run(scenario)


def test_admin_only_moves_are_refused_to_reviewers(run):
    async def scenario(s):
        for status, action in (("approved", "unpublish"), ("unpublished", "republish"), ("approved", "hold")):
            course_id = await assigned(s, status)
            with pytest.raises(Rejected) as error:
                await reviewer_move(s, course_id, action, "why")
            assert error.value.code == "bad_action"

    run(scenario)


def test_an_unknown_action_is_refused(run):
    async def scenario(s):
        course_id = await make(s)
        with pytest.raises(Rejected) as error:
            await s.reviews.move(course_id, viewer="a", admin=True, who="x", action="explode")
        assert error.value.code == "bad_action"
        assert await s.reviews.move("missing", viewer="a", admin=False, who="x", action="submit") is None

    run(scenario)


def test_two_moves_from_the_same_status_only_one_succeeds(run):
    async def scenario(s):
        course_id = await make(s, "submitted")
        first = ReviewEvent(course_id=course_id, actor_id="r", action="start_review",
                            from_status_id=s.ids["submitted"], to_status_id=s.ids["in_review"])
        second = ReviewEvent(course_id=course_id, actor_id="r2", action="approve",
                             from_status_id=s.ids["submitted"], to_status_id=s.ids["approved"])
        assert await s.repository.apply_move(course_id, s.ids["submitted"], first) is True
        assert await s.repository.apply_move(course_id, s.ids["submitted"], second) is False
        assert [e.action for e in await s.repository.events_of(course_id)] == ["start_review"]
        assert await key_of(s, course_id) == "in_review"

    run(scenario)


def test_every_move_writes_one_event_with_actor_from_to_and_feedback_and_is_audited(run):
    async def scenario(s):
        course_id = await assigned(s, "submitted")
        await reviewer_move(s, course_id, "request_changes", "fix")
        (event,) = await s.repository.events_of(course_id)
        assert (event.actor_id, event.action, event.from_status_id, event.to_status_id, event.feedback) == (
            "r", "request_changes", s.ids["submitted"], s.ids["changes_requested"], "fix")
        audited = [e for e in await s.audit.recent(20) if e.action == "course.request_changes"]
        assert [(e.actor, e.target, e.detail) for e in audited] == [("Rae", "C", {"course_id": course_id})]

    run(scenario)


def test_timeline_is_newest_first_with_names_admin_and_former_staff_fallback(run):
    async def scenario(s):
        course_id = await assigned(s, "draft")
        await s.reviews.move(course_id, viewer="a", admin=False, who="Ann", action="submit")
        await reviewer_move(s, course_id, "request_changes", "fix")
        await s.repository.add(ReviewEvent(course_id=course_id, actor_id="ghost", action="withdraw",
                                           from_status_id=s.ids["submitted"], to_status_id=s.ids["draft"]))
        await s.repository.add(ReviewEvent(course_id=course_id, actor_id="admin", action="approve",
                                           from_status_id=s.ids["submitted"], to_status_id=s.ids["approved"]))
        timeline = await s.reviews.timeline(course_id)
        assert [e.who for e in timeline] == ["Admin", "Former staff member", "Rae", "Ann"]
        assert (timeline[2].action_label, timeline[2].from_label, timeline[2].to_label, timeline[2].feedback) == (
            "Request changes", "Submitted", "Changes requested", "fix")
        tones = [(await s.statuses.get(s.ids[key])).tone for key in ("approved", "draft", "changes_requested", "submitted")]
        assert [e.to_tone for e in timeline] == tones

    run(scenario)


def test_latest_feedback_picks_the_newest_non_empty_feedback_per_course(run):
    async def scenario(s):
        one, two, three = await assigned(s, "submitted"), await make(s, "submitted"), await make(s, "submitted")
        await reviewer_move(s, one, "request_changes", "first")
        await s.repository.change(Course, one, status_id=s.ids["submitted"])
        await reviewer_move(s, one, "request_changes", "second")
        await s.repository.add(ReviewEvent(course_id=one, actor_id="a", action="submit",
                                           from_status_id=s.ids["changes_requested"], to_status_id=s.ids["submitted"]))
        await s.repository.add(ReviewEvent(course_id=two, actor_id="a", action="submit",
                                           from_status_id=s.ids["draft"], to_status_id=s.ids["submitted"]))
        assert await s.reviews.latest_feedback([one, two, three]) == {one: "second"}
        assert await s.reviews.latest_feedback([]) == {}

    run(scenario)


def test_assign_is_idempotent_and_refuses_the_author_and_unknown_people(run):
    async def scenario(s):
        course_id = await make(s)
        s.staff.extend([("a", "Ann"), ("r", "Rae")])
        assert await s.reviews.assign("Admin", course_id, "r") is True
        assert await s.reviews.assign("Admin", course_id, "r") is True
        assert [(r.id, r.name) for r in await s.reviews.reviewers(course_id)] == [("r", "Rae")]
        for bad in ("a", "nobody"):
            with pytest.raises(Rejected) as error:
                await s.reviews.assign("Admin", course_id, bad)
            assert error.value.code == "bad_reviewer"
        assert await s.reviews.assign("Admin", "missing", "r") is False
        assert [e.action for e in await s.audit.recent(20)].count("course.reviewers") == 2

    run(scenario)


def test_unassign_removes_access_to_reviewer_moves(run):
    async def scenario(s):
        course_id = await assigned(s, "submitted")
        assert await s.reviews.unassign("Admin", course_id, "r") is True
        assert await s.reviews.unassign("Admin", course_id, "r") is True
        assert await s.reviews.unassign("Admin", "missing", "r") is False
        with pytest.raises(Rejected):
            await reviewer_move(s, course_id, "start_review")

    run(scenario)


def test_assigned_to_lists_a_reviewers_courses_with_status(run):
    async def scenario(s):
        one = await assigned(s, "submitted")
        two = await assigned(s, "in_review")
        await make(s, "submitted")
        listed = await s.reviews.assigned_to("r")
        assert [(c.id, st.key) for c, st in listed] == [(two, "in_review"), (one, "submitted")]
        assert await s.reviews.assigned_to("nobody") == []

    run(scenario)


def test_set_dates_stores_them_and_refuses_end_before_start_and_accepts_equal_or_empty(run):
    async def scenario(s):
        course_id = await make(s)
        updated = await s.reviews.set_dates("Admin", course_id, date(2026, 1, 1), date(2026, 2, 1))
        assert (updated.starts_on, updated.ends_on) == (date(2026, 1, 1), date(2026, 2, 1))
        with pytest.raises(Rejected) as error:
            await s.reviews.set_dates("Admin", course_id, date(2026, 3, 1), date(2026, 2, 1))
        assert error.value.code == "bad_dates"
        assert (await s.reviews.set_dates("Admin", course_id, date(2026, 3, 1), date(2026, 3, 1))).ends_on == date(2026, 3, 1)
        cleared = await s.reviews.set_dates("Admin", course_id, None, None)
        assert (cleared.starts_on, cleared.ends_on) == (None, None)
        assert await s.reviews.set_dates("Admin", "missing", None, None) is None
        assert [e.action for e in await s.audit.recent(20)].count("course.dates") == 3

    run(scenario)


def test_actions_lists_only_what_the_viewer_may_do_in_sort_order_without_duplicates(run):
    async def scenario(s):
        course_id = await assigned(s, "submitted")
        course = await s.repository.get(Course, course_id)
        assert [a.key for a in await s.reviews.actions(course, "r", False)] == [
            "start_review", "approve", "request_changes", "hold"]
        assert [(a.label, a.needs_feedback) for a in await s.reviews.actions(course, "r", False)][2] == (
            "Request changes", True)
        assert [a.key for a in await s.reviews.actions(course, "a", False)] == ["withdraw"]
        assert [a.key for a in await s.reviews.actions(course, "stranger", False)] == []
        assert [a.key for a in await s.reviews.actions(course, None, True)] == [
            "start_review", "approve", "request_changes", "hold"]

    run(scenario)


def test_deleting_a_course_removes_its_review_events_and_reviewers(run):
    async def scenario(s):
        course_id = await make(s)
        await s.reviews.move(course_id, viewer="a", admin=False, who="Ann", action="submit")
        await s.reviews.move(course_id, viewer="a", admin=False, who="Ann", action="withdraw")
        s.staff.extend([("a", "Ann"), ("r", "Rae")])
        await s.reviews.assign("Admin", course_id, "r")
        assert await s.repository.find(ReviewEvent, ReviewEvent.course_id == course_id)
        assert await s.repository.find(CourseReviewer, CourseReviewer.course_id == course_id)
        assert await s.courses.delete("a", "Ann", course_id)
        assert await s.repository.find(ReviewEvent, ReviewEvent.course_id == course_id) == []
        assert await s.repository.find(CourseReviewer, CourseReviewer.course_id == course_id) == []

    run(scenario)
