"""Submitting courses, reviewing the assigned ones and the Reviews page, through the real application."""

import pytest

from tests.academy.conftest import assign_reviewer_in_database
from tests.academy.test_courses_web import COURSES, general, lesson, make
from tests.academy.test_resources_web import post, switch
from tests.interview_management.conftest import world  # noqa: F401  (fixture)
from tests.interview_management.test_portal import SECRET
from tests.test_staff_auth import admin, get, sign_in, staff, web  # noqa: F401  (fixtures and helpers)

EMPTY = "No course is waiting for your review."


@pytest.fixture
def sam(admin, web):  # noqa: F811
    web.people = {name: staff(admin, name).id for name in ("sam", "kim", "lee")}
    sign_in(web, "sam", SECRET)
    return web


def move(web, cid, action, feedback=""):
    return post(web, f"{COURSES}/{cid}/move", {"action": action, "feedback": feedback})


def submitted(web, title="Python", reviewer="kim", feedback_title=""):
    """A course by sam with a lesson, submitted, and assigned to the reviewer."""
    cid = make(web, title)
    lesson(web, cid)
    assert move(web, cid, "submit").status_code == 303
    assign_reviewer_in_database(web, cid, web.people[reviewer])
    return cid


def test_reviews_menu_item_shows_for_staff_and_lists_only_assigned_courses_with_status(sam):
    cid = submitted(sam, "Python")
    other = make(sam, "Other")
    lesson(sam, other)
    move(sam, other, "submit")
    assert 'href="/academy/reviews"' in get(sam, "/staff").text
    switch(sam, "kim")
    page = get(sam, "/academy/reviews").text
    assert "Python" in page and "Submitted" in page and "Sam" in page and f"{COURSES}/{cid}" in page
    assert "Other" not in page and EMPTY not in page


def test_reviews_page_is_empty_with_the_message_for_everyone_else(sam):
    submitted(sam)
    assert EMPTY in get(sam, "/academy/reviews").text  # the author is not a reviewer
    switch(sam, "lee")
    assert EMPTY in get(sam, "/academy/reviews").text


def test_owner_submits_from_the_edit_page_and_sees_submitted_and_the_history(sam):
    cid = make(sam)
    lesson(sam, cid)
    page = get(sam, f"{COURSES}/{cid}/edit").text
    assert "Submit for review" in page and "Withdraw" not in page and "History" in page
    reply = move(sam, cid, "submit")
    assert reply.status_code == 303 and reply.headers["location"].startswith(f"{COURSES}/{cid}/edit?notice=")
    page = get(sam, reply.headers["location"]).text
    assert "Submitted" in page and "Withdraw" in page and "Submit for review: Draft" in page
    assert "This course cannot be edited while it is Submitted." in page
    assert 'name="title"' not in page and "Add lesson" not in page and "Delete course" not in page
    assert "Submit for review</button>" not in page


def test_owner_cannot_see_review_buttons_and_a_hand_made_approve_post_is_refused_and_changes_nothing(sam):
    cid = make(sam)
    lesson(sam, cid)
    move(sam, cid, "submit")
    page = get(sam, f"{COURSES}/{cid}/edit").text
    assert "Approve" not in page and "Request changes" not in page
    reply = move(sam, cid, "approve")
    assert reply.status_code == 200 and "That is not possible for this course now." in reply.text
    assert "Submitted" in get(sam, f"{COURSES}/{cid}/edit").text


def test_reviewer_approves_from_the_course_page_and_the_catalog_then_shows_it(sam):
    cid = submitted(sam)
    assert "Python" not in get(sam, "/academy/catalog").text
    switch(sam, "kim")
    page = get(sam, f"{COURSES}/{cid}").text
    assert "Approve" in page and "Request changes" in page and 'name="feedback"' in page and "History" in page
    reply = move(sam, cid, "approve")
    assert reply.status_code == 303 and reply.headers["location"].startswith(f"{COURSES}/{cid}?notice=")
    assert "Approve: Submitted" in get(sam, reply.headers["location"]).text
    assert "Python" in get(sam, "/academy/catalog").text


def test_request_changes_without_feedback_shows_the_message_and_keeps_the_status(sam):
    cid = submitted(sam)
    switch(sam, "kim")
    reply = move(sam, cid, "request_changes", "  ")
    assert reply.status_code == 200 and "Write feedback for the author first." in reply.text
    assert "Submitted" in get(sam, "/academy/reviews").text


def test_create_course_shows_the_latest_feedback_next_to_the_status(sam):
    cid = submitted(sam)
    assert "Latest feedback" in get(sam, "/academy/created").text
    switch(sam, "kim")
    assert move(sam, cid, "request_changes", "Add a quiz\nand more").status_code == 303
    switch(sam, "sam")
    page = get(sam, "/academy/created").text
    assert "Changes requested" in page
    assert "Add a quiz" in page and "and more" in page


def test_feedback_and_names_are_escaped_in_history_and_feedback_cell(sam):
    cid = submitted(sam)
    switch(sam, "kim")
    move(sam, cid, "request_changes", "<script>alert(1)</script>")
    for address in (f"{COURSES}/{cid}", "/academy/reviews"):
        assert "<script>alert(1)</script>" not in get(sam, address).text
    switch(sam, "sam")
    for address in (f"{COURSES}/{cid}/edit", "/academy/created"):
        page = get(sam, address).text
        assert "<script>alert(1)</script>" not in page and "&lt;script&gt;alert(1)&lt;/script&gt;" in page


def test_the_reviewers_course_page_history_escapes_feedback_positively(sam):
    cid = submitted(sam)
    switch(sam, "kim")
    move(sam, cid, "request_changes", "<script>alert(1)</script>")
    page = get(sam, f"{COURSES}/{cid}").text
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;alert(1)&lt;/script&gt;" in page


def test_an_edit_post_to_a_non_editable_course_shows_the_message_not_a_500(sam):
    cid = submitted(sam)
    reply = post(sam, f"{COURSES}/{cid}", {"title": "New", "description": "x", "category_id": general(sam)})
    assert reply.status_code == 200 and "This course cannot be edited in its current status." in reply.text


def test_unassigned_staff_get_404_on_another_course_in_review(sam):
    cid = submitted(sam)
    switch(sam, "lee")
    assert get(sam, f"{COURSES}/{cid}").status_code == 404
    assert move(sam, cid, "approve").status_code == 404
    assert move(sam, "nope", "approve").status_code == 404
