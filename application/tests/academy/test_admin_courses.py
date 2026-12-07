"""The Admin as an author: create, publish, unpublish, delete, and versions that wait for Publish."""

import re

from tests.academy.test_admin_web import ADMIN, as_admin, htmx
from tests.academy.test_courses_web import COURSES, general, htmx_post, lesson, lesson_ids, sam  # noqa: F401
from tests.academy.test_learning_web import mark
from tests.academy.test_resources_web import BASE as RESOURCES, add_link, only_id, post, switch
from tests.interview_management.conftest import world  # noqa: F401  (fixture)
from tests.test_staff_auth import admin, get, web  # noqa: F401  (fixtures and helpers)


def create(web, title="Safety"):  # noqa: F811
    as_admin(web)
    reply = post(web, COURSES, {"title": title, "description": "Read me", "category_id": general(web)})
    assert reply.status_code == 303
    return reply.headers["location"].removesuffix("/edit").rsplit("/", 1)[1]


def act(web, cid, action):  # noqa: F811
    return htmx(web, f"{ADMIN}/{cid}/{action}")


def draft_of(web, cid):  # noqa: F811
    return act(web, cid, "edit").headers["hx-redirect"].removesuffix("/edit").rsplit("/", 1)[1]


def catalog(web):  # noqa: F811
    switch(web, "kim")
    page = get(web, "/academy/catalog").text
    as_admin(web)
    return page


def test_the_list_offers_add_course_and_filters_in_one_row(sam):
    as_admin(sam)
    page = get(sam, ADMIN).text
    assert "Add course" in page and f'hx-get="{COURSES}/new"' in page
    assert "ui-filter-bar" in page


def test_the_admin_publishes_and_unpublishes_without_review(sam):
    cid = create(sam)
    assert "Add at least one lesson" in act(sam, cid, "publish").text
    add_link(sam, "Handbook")
    assert lesson(sam, cid, "One", "", only_id(get(sam, RESOURCES).text)).status_code == 303
    page = get(sam, f"{ADMIN}/{cid}").text
    assert "Submit for review" not in page and "Reviewers" not in page and ">Publish<" in page
    assert "Safety" not in catalog(sam)
    assert act(sam, cid, "publish").status_code == 204
    shown = catalog(sam)
    assert "Safety" in shown and "Admin" in shown
    page = get(sam, f"{ADMIN}/{cid}").text
    assert "Published" in page and "Version 1" in page
    assert act(sam, cid, "unpublish").status_code == 204
    assert "Safety" not in catalog(sam)
    assert act(sam, cid, "publish").status_code == 204
    assert "Safety" in catalog(sam) and "Version 1" in get(sam, f"{ADMIN}/{cid}").text


def test_changes_wait_for_publish_and_learners_keep_finished_lessons(sam):
    cid = create(sam)
    lesson(sam, cid, "One")
    lesson(sam, cid, "Two")
    act(sam, cid, "publish")
    switch(sam, "kim")
    post(sam, f"{COURSES}/{cid}/enrol")
    one = re.findall(rf'{COURSES}/{cid}\?lesson=([0-9a-f]+)"', get(sam, f"{COURSES}/{cid}").text)[0]
    htmx_post(sam, f"{COURSES}/{cid}/lessons/{one}/done")
    as_admin(sam)
    assert lesson(sam, cid, "Sneaky").status_code == 200  # the live version is not editable
    draft = draft_of(sam, cid)
    assert draft != cid and draft_of(sam, cid) == draft
    post(sam, f"{COURSES}/{draft}", {"title": "Safety first", "description": "New", "category_id": general(sam)})
    two = lesson_ids(sam, draft)[1]
    htmx_post(sam, f"{COURSES}/{draft}/lessons/{two}/delete")
    lesson(sam, draft, "Three")
    table = get(sam, ADMIN).text.split('id="courses-table"', 1)[1]
    assert table.count(f'href="{ADMIN}/') == 1 and "Safety first" not in table
    assert "Safety first" not in catalog(sam)
    assert act(sam, cid, "publish").status_code == 204
    assert get(sam, f"{COURSES}/{draft}/edit").status_code == 404
    switch(sam, "kim")
    page = get(sam, f"{COURSES}/{cid}").text
    assert "Safety first" in page and "Three" in page and ">Two</span>" not in page
    assert f"{COURSES}/{cid}/lessons/{one}/undone" in get(sam, f"{COURSES}/{cid}?lesson={one}").text  # still ticked


def test_discarding_changes_and_deleting(sam):
    cid = create(sam)
    lesson(sam, cid, "One")
    act(sam, cid, "publish")
    draft = draft_of(sam, cid)
    assert act(sam, cid, "discard").status_code == 204
    assert get(sam, f"{COURSES}/{draft}/edit").status_code == 404
    draft = draft_of(sam, cid)
    assert act(sam, cid, "delete").status_code == 204
    assert get(sam, f"{COURSES}/{draft}/edit").status_code == 404
    assert "No courses have been created yet." in get(sam, ADMIN).text


def test_staff_courses_and_staff_users_cannot_use_the_admin_actions(sam):
    cid = create(sam)
    switch(sam, "sam")
    for action in ("publish", "unpublish", "edit", "discard"):
        assert htmx_post(sam, f"{ADMIN}/{cid}/{action}").status_code == 403
    made = post(sam, COURSES, {"title": "Mine", "description": "", "category_id": general(sam)})
    mine = made.headers["location"].removesuffix("/edit").rsplit("/", 1)[1]
    as_admin(sam)
    for action in ("publish", "unpublish", "edit", "discard"):
        assert act(sam, mine, action).status_code == 404
