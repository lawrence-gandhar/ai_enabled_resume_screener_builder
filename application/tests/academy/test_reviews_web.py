"""Submitting courses, reviewing the assigned ones and the Reviews page, through the real application."""

import re

import pytest

from tests.academy.conftest import assign_reviewer_in_database
from tests.academy.test_courses_web import COURSES, general, htmx_post, lesson, make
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
    """Posts a move exactly as the page's form does: HTMX, the clicked button's action and the feedback."""
    return htmx_post(web, f"{COURSES}/{cid}/move", {"action": action, "feedback": feedback})


def submitted(web, title="Python", reviewer="kim", feedback_title=""):
    """A course by sam with a lesson, submitted, and assigned to the reviewer."""
    cid = make(web, title)
    lesson(web, cid)
    assert move(web, cid, "submit").status_code == 204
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
    assert reply.status_code == 204 and reply.headers["hx-redirect"].startswith(f"{COURSES}/{cid}/edit?notice=")
    page = get(sam, reply.headers["hx-redirect"]).text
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
    assert reply.headers["hx-reswap"] == "none" and "hx-redirect" not in reply.headers
    assert "Submitted" in get(sam, f"{COURSES}/{cid}/edit").text


def test_reviewer_approves_from_the_course_page_and_the_catalog_then_shows_it(sam):
    cid = submitted(sam)
    assert "Python" not in get(sam, "/academy/catalog").text
    switch(sam, "kim")
    page = get(sam, f"{COURSES}/{cid}").text
    assert "Approve" in page and "Request changes" in page and 'name="feedback"' in page and "History" in page
    reply = move(sam, cid, "approve")
    assert reply.status_code == 204 and reply.headers["hx-redirect"].startswith(f"{COURSES}/{cid}?notice=")
    assert "Approve: Submitted" in get(sam, reply.headers["hx-redirect"]).text
    assert "Python" in get(sam, "/academy/catalog").text


def test_request_changes_without_feedback_shows_the_message_and_keeps_the_status(sam):
    cid = submitted(sam)
    switch(sam, "kim")
    reply = move(sam, cid, "request_changes", "  ")
    assert reply.status_code == 200 and "Write feedback for the author first." in reply.text
    assert reply.headers["hx-reswap"] == "none" and "hx-redirect" not in reply.headers
    assert "Submitted" in get(sam, "/academy/reviews").text


def test_create_course_shows_the_latest_feedback_next_to_the_status(sam):
    cid = submitted(sam)
    assert "Latest feedback" in get(sam, "/academy/created").text
    switch(sam, "kim")
    assert move(sam, cid, "request_changes", "Add a quiz\nand more").status_code == 204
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


def no_old_markup(page):
    assert "style=" not in page and "onsubmit" not in page and "data-confirm" not in page
    assert not re.search(r"<[^>]* on\w+=", page) and 'class="badge' not in page


def unique_ids(page):
    ids = re.findall(r'\sid="([^"]*)"', page)
    assert len(ids) == len(set(ids)), sorted(i for i in ids if ids.count(i) > 1)
    for target in re.findall(r'<label[^>]*\sfor="([^"]*)"', page):
        assert target in ids, target


def test_reviews_page_is_a_card_with_the_shared_table_and_an_icon_open_action(sam):
    cid = submitted(sam, "<script>alert(1)</script>")
    switch(sam, "kim")
    page = get(sam, "/academy/reviews").text
    no_old_markup(page)
    assert page.count("<table") == 1 and "ui-table" in page and "Assigned to you" in page
    for column in ("Title", "Author", "Status"):
        assert f">{column}</th>" in page
    row = next(r for r in re.findall(r"<tr>.*?</tr>", page, re.S) if "script" in r)
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;alert(1)&lt;/script&gt;" in row
    assert re.search(r'<span class="ui-badge ui-badge--\w+">Submitted</span>', row) and "Sam" in row
    assert f'href="{COURSES}/{cid}"' in row and 'title="Open" aria-label="Open"' in row
    unique_ids(page)


def test_reviews_page_empty_state_uses_the_shared_table(sam):
    page = get(sam, "/academy/reviews").text
    no_old_markup(page)
    assert EMPTY in page and "<table" not in page


def test_the_reviewer_review_card_is_one_htmx_form_with_the_feedback_and_text_buttons(sam):
    cid = submitted(sam)
    switch(sam, "kim")
    page = get(sam, f"{COURSES}/{cid}").text
    no_old_markup(page)
    form = re.search(r'<form[^>]*hx-post="' + f"{COURSES}/{cid}" + r'/move".*?</form>', page, re.S).group(0)
    assert 'hx-swap="none"' in form and "_csrf_token" not in form and "<table" not in form
    assert re.search(r'<label[^>]*for="review-feedback"', form)
    assert re.search(r'<textarea[^>]*id="review-feedback"[^>]*name="feedback"', form)
    for key, label in (("approve", "Approve"), ("request_changes", "Request changes")):
        assert re.search(rf'<button type="submit" name="action" value="{key}" class="btn btn-light ui-button">{label}</button>',
                         form)
    assert 'class="ui-form-actions"' in form
    unique_ids(page)
    assert "ui-content-tree" not in form and "ui-content-tree" in page  # the outline, outside the form


def test_a_move_posted_as_the_page_does_keeps_the_action_and_the_feedback(sam):
    cid = submitted(sam)
    switch(sam, "kim")
    reply = htmx_post(sam, f"{COURSES}/{cid}/move", {"action": "request_changes", "feedback": "Add <b>a quiz</b>"})
    assert reply.status_code == 204 and reply.headers["hx-redirect"] == f"{COURSES}/{cid}?notice=request_changes"
    page = get(sam, reply.headers["hx-redirect"]).text
    assert "Changes requested." in page and "Add &lt;b&gt;a quiz&lt;/b&gt;" in page and "Add <b>a quiz</b>" not in page


def test_a_reviewer_can_hold_and_resume_and_a_bad_action_is_refused_with_the_message(sam):
    cid = submitted(sam)
    switch(sam, "kim")
    assert move(sam, cid, "start_review").status_code == 204
    assert move(sam, cid, "hold", "Waiting").headers["hx-redirect"].endswith("notice=hold")
    assert move(sam, cid, "resume_review").headers["hx-redirect"].endswith("notice=resume_review")
    bad = move(sam, cid, "nonsense")
    assert bad.status_code == 200 and "That is not possible for this course now." in bad.text
    assert bad.headers["hx-reswap"] == "none"


def test_a_plain_post_to_move_is_answered_the_same_way_as_the_htmx_post(sam):
    cid = submitted(sam)
    switch(sam, "kim")
    reply = post(sam, f"{COURSES}/{cid}/move", {"action": "approve", "feedback": ""})
    assert reply.status_code == 204 and reply.headers["hx-redirect"].startswith(f"{COURSES}/{cid}?notice=")
