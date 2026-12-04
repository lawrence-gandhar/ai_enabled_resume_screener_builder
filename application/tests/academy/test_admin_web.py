"""The Admin's Academy pages (courses, unpublish and republish, dashboard, person page), through the real application."""

import re

import pytest

from tests.academy.test_courses_web import COURSES, lesson, make, sam  # noqa: F401
from tests.academy.test_learning_web import LESSONS, _ids, enrolled, mark, published
from tests.academy.test_ratings_web import rate
from tests.academy.test_resources_web import post, switch
from tests.interview_management.conftest import world  # noqa: F401  (fixture)
from tests.interview_management.test_portal import SECRET
from tests.test_staff_auth import ADMIN_PASSWORD, admin, get, sign_in, staff, web  # noqa: F401  (fixtures and helpers)

ADMIN = "/academy/admin/courses"
EMPTY = "This person has not enrolled in any course yet."


def as_admin(web):  # noqa: F811
    web.cookies.clear()
    assert sign_in(web, "admin", ADMIN_PASSWORD).status_code == 303


def test_the_admin_sees_every_course_with_author_status_learners_and_rating(sam):
    cid = enrolled(sam)
    rate(sam, cid, 4, "Good")
    switch(sam, "sam")
    make(sam, "Draft one")
    as_admin(sam)
    page = get(sam, ADMIN).text
    assert "Python" in page and "Draft one" in page and f"{ADMIN}/{cid}" in page
    assert "Sam" in page and "Approved" in page and "Draft" in page
    assert "4.0 (1)" in page and "Unpublish" in page and "Lessons" in page and "Learners" in page


def test_the_admin_list_has_an_empty_state(sam):
    as_admin(sam)
    assert "No courses have been created yet." in get(sam, ADMIN).text


def test_the_admin_unpublishes_a_course_and_it_leaves_the_catalog_and_the_author_cannot_republish_it(sam):
    cid = published(sam)
    as_admin(sam)
    reply = post(sam, f"{ADMIN}/{cid}/unpublish")
    assert reply.status_code == 303 and reply.headers["location"] == f"{ADMIN}/{cid}?notice=unpublished"
    page = get(sam, reply.headers["location"]).text
    assert "Course unpublished." in page and "Unpublished by Admin" in page
    assert "Republish" in get(sam, ADMIN).text
    switch(sam, "kim")
    assert "Python" not in get(sam, "/academy/catalog").text
    switch(sam, "sam")
    refused = post(sam, f"{COURSES}/{cid}/publish")
    assert refused.status_code == 200 and "An administrator unpublished this course." in refused.text
    assert "Unpublished" in get(sam, "/academy/created").text
    assert post(sam, f"{ADMIN}/{cid}/unpublish").status_code == 403


def test_the_admin_republishes_and_the_course_returns_to_the_catalog(sam):
    cid = published(sam)
    as_admin(sam)
    post(sam, f"{ADMIN}/{cid}/unpublish")
    reply = post(sam, f"{ADMIN}/{cid}/republish")
    assert reply.status_code == 303 and reply.headers["location"] == f"{ADMIN}/{cid}?notice=republished"
    assert "Course republished." in get(sam, reply.headers["location"]).text
    assert post(sam, f"{ADMIN}/{cid}/republish").status_code == 303  # harmless to repeat
    switch(sam, "kim")
    assert "Python" in get(sam, "/academy/catalog").text


def test_an_enrolled_learner_keeps_the_unpublished_course(sam):
    cid = enrolled(sam)
    as_admin(sam)
    post(sam, f"{ADMIN}/{cid}/unpublish")
    switch(sam, "kim")
    assert get(sam, f"{COURSES}/{cid}").status_code == 200
    assert "Python" in get(sam, "/academy").text


def test_the_admin_course_detail_shows_learners_progress_and_comments_with_names(sam, admin):  # noqa: F811
    staff(admin, "lee")
    cid = enrolled(sam)
    LESSONS[cid] = _ids(sam, cid)
    mark(sam, cid, 0)
    mark(sam, cid, 1)
    rate(sam, cid, 5, "Line one\nLine two")
    switch(sam, "lee")
    post(sam, f"{COURSES}/{cid}/enrol")
    mark(sam, cid, 0)
    as_admin(sam)
    page = get(sam, f"{ADMIN}/{cid}").text
    assert "Python" in page and "By Sam" in page and "Learn it" in page
    assert "Kim" in page and "Completed" in page and "2 of 2" in page
    assert "Lee" in page and "In progress" in page and "1 of 2" in page
    assert "5.0 (1)" in page and "Line one\nLine two" in page and "5 of 5" in page
    assert "One" in page and "Two" in page


def test_unknown_course_ids_give_404_on_the_admin_routes(sam):
    as_admin(sam)
    assert get(sam, f"{ADMIN}/nope").status_code == 404
    assert post(sam, f"{ADMIN}/nope/unpublish").status_code == 404
    assert post(sam, f"{ADMIN}/nope/republish").status_code == 404


def test_staff_get_403_on_every_admin_academy_route_and_signed_out_requests_go_to_login(sam):
    cid = published(sam)
    for path in (ADMIN, f"{ADMIN}/{cid}"):
        assert get(sam, path).status_code == 403
    for path in (f"{ADMIN}/{cid}/unpublish", f"{ADMIN}/{cid}/republish"):
        assert post(sam, path).status_code == 403
    assert "Draft" not in get(sam, "/academy/created").text
    sam.cookies.clear()
    for path in (ADMIN, f"{ADMIN}/{cid}"):
        reply = get(sam, path)
        assert reply.status_code == 303 and reply.headers["location"].startswith("/login")


def test_the_admin_menu_has_academy_courses_and_the_staff_menu_does_not(sam):
    as_admin(sam)
    page = get(sam, "/").text
    assert f'href="{ADMIN}"' in page and "Academy" in page
    for staff_only in ("/academy/created", "/academy/catalog", "/academy/resources"):
        assert f'href="{staff_only}"' not in page
    assert 'href="/academy"' not in page
    switch(sam, "sam")
    assert f'href="{ADMIN}"' not in get(sam, "/staff").text


def test_the_admin_dashboard_shows_the_academy_numbers_with_and_without_data(sam):
    as_admin(sam)
    empty = get(sam, "/").text
    for label in ("Courses", "Published courses", "Learners", "Completions"):
        assert re.search(rf'ui-tile__label">{label}</div><div class="ui-tile__value">0<', empty)
    switch(sam, "sam")
    cid = enrolled(sam)
    LESSONS[cid] = _ids(sam, cid)
    mark(sam, cid, 0)
    mark(sam, cid, 1)
    switch(sam, "sam")
    make(sam, "Draft one")
    as_admin(sam)
    page = get(sam, "/").text
    section = page.split("Completions")[0].rsplit("Academy", 1)[1]
    assert "Published courses" in section and re.search(r">\s*2\s*<", section)
    tail = page.split("Completions", 1)[1]
    assert re.search(r">\s*1\s*<", tail)


def test_the_person_page_lists_the_persons_courses_with_state_and_progress(sam, admin):  # noqa: F811
    kim = staff(admin, "zed")
    cid = enrolled(sam, "Python")
    mark(sam, cid, 0)
    switch(sam, "sam")
    other = published(sam, "Go", ("One",))
    switch(sam, "kim")
    post(sam, f"{COURSES}/{other}/enrol")
    mark(sam, other, 0)
    switch(sam, "sam")
    left = published(sam, "Rust", ("One",))
    switch(sam, "kim")
    post(sam, f"{COURSES}/{left}/enrol")
    post(sam, f"{COURSES}/{left}/unenrol")
    as_admin(sam)
    people = get(sam, "/learning/staff").text
    kim_id = re.search(r'/learning/staff/([0-9a-f]+)"[^>]*>', people.split("Kim")[1]).group(1)
    page = get(sam, f"/learning/staff/{kim_id}").text
    assert "Python" in page and "In progress" in page and "1 of 2" in page
    assert "Go" in page and "Completed" in page and "1 of 1" in page
    assert "Rust" in page and "Left" in page and "Sam" in page and EMPTY not in page
    zed = get(sam, f"/learning/staff/{kim.id}").text
    assert EMPTY in zed


def test_admin_course_actions_appear_in_the_audit_log_with_labels(sam):
    cid = published(sam)
    as_admin(sam)
    post(sam, f"{ADMIN}/{cid}/unpublish")
    post(sam, f"{ADMIN}/{cid}/republish")
    page = get(sam, "/audit").text
    assert "Unpublished course (Admin)" in page and "Republished course (Admin)" in page
    assert "admin" in page and "Python" in page


def test_titles_comments_and_names_are_escaped_on_the_admin_pages(sam):
    cid = published(sam, "<b>Bold</b>")
    switch(sam, "kim")
    post(sam, f"{COURSES}/{cid}/enrol")
    rate(sam, cid, 3, "<script>alert(1)</script>")
    as_admin(sam)
    for path in (ADMIN, f"{ADMIN}/{cid}"):
        page = get(sam, path).text
        assert "<b>Bold</b>" not in page and "&lt;b&gt;Bold&lt;/b&gt;" in page
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;alert(1)&lt;/script&gt;" in page


def test_the_admin_cannot_lock_or_republish_a_plain_draft_by_hand(sam):
    cid = make(sam, "Plain")
    as_admin(sam)
    assert post(sam, f"{ADMIN}/{cid}/republish").status_code == 303
    page = get(sam, f"{ADMIN}/{cid}").text
    assert "Draft" in page and "Approved" not in page.split("About this course")[1].split("Learners")[0]
    assert post(sam, f"{ADMIN}/{cid}/unpublish").status_code == 303
    assert "Unpublished by Admin" not in get(sam, f"{ADMIN}/{cid}").text
    switch(sam, "sam")
    lesson(sam, cid)
    assert post(sam, f"{COURSES}/{cid}/publish").status_code == 303  # not locked: the author can publish
