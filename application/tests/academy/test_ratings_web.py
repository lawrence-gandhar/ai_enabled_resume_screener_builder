"""Rating courses and resources on the Academy's pages, through the real application."""

import re

import pytest

from tests.academy.test_courses_web import COURSES, RESOURCES, lesson, make, sam  # noqa: F401
from tests.academy.test_learning_web import enrolled, published
from tests.academy.test_resources_web import add_link, only_id, post, switch
from tests.academy.conftest import approve_in_database
from tests.interview_management.conftest import world  # noqa: F401  (fixture)
from tests.test_staff_auth import ADMIN_PASSWORD, admin, get, sign_in, staff, web  # noqa: F401  (fixtures and helpers)

CATALOG = "/academy/catalog"


def rate(web, cid, stars, comment="", path=""):
    data = {"comment": comment} if stars is None else {"stars": str(stars), "comment": comment}
    return post(web, path or f"{COURSES}/{cid}/rate", data)


def with_resource(web):
    """Sam owns a published course with a lesson using his link resource; kim is enrolled, then signed in."""
    add_link(web, "Docs")
    rid = only_id(get(web, RESOURCES).text)
    cid = make(web)
    lesson(web, cid, "Read", "", rid)
    approve_in_database(web, cid)
    switch(web, "kim")
    post(web, f"{COURSES}/{cid}/enrol")
    return cid, rid


def test_an_enrolled_learner_rates_a_course_and_sees_it_on_the_page_and_in_the_catalog(sam):
    cid = enrolled(sam)
    assert "No ratings yet" in get(sam, f"{COURSES}/{cid}").text
    reply = rate(sam, cid, 4, "Good")
    assert reply.status_code == 303 and reply.headers["location"] == f"{COURSES}/{cid}?notice=rated"
    page = get(sam, reply.headers["location"]).text
    assert "Your rating is saved." in page and "4.0 (1)" in page
    row = get(sam, CATALOG).text
    assert "Rating" in row and "4.0 (1)" in row


def test_rating_again_changes_it_and_the_average(sam, admin):
    staff(admin, "lee")
    cid = enrolled(sam)
    rate(sam, cid, 5, "Great")
    switch(sam, "lee")
    post(sam, f"{COURSES}/{cid}/enrol")
    rate(sam, cid, 2)
    assert "3.5 (2)" in get(sam, f"{COURSES}/{cid}").text
    rate(sam, cid, 4, "Better")
    page = get(sam, f"{COURSES}/{cid}").text
    assert "4.5 (2)" in page and "3.5 (2)" not in page
    assert '<option value="4" selected>' in page


def test_a_learner_who_left_can_still_rate(sam):
    cid = enrolled(sam)
    post(sam, f"{COURSES}/{cid}/unenrol")
    assert rate(sam, cid, 3).headers["location"] == f"{COURSES}/{cid}?notice=rated"
    assert "3.0 (1)" in get(sam, CATALOG).text


def test_a_participant_who_never_enrolled_and_the_author_get_404_when_rating_a_course(sam):
    cid = published(sam)
    assert rate(sam, cid, 5).status_code == 404  # the author
    switch(sam, "kim")
    assert rate(sam, cid, 5).status_code == 404  # never enrolled
    assert rate(sam, "nope", 5).status_code == 404
    assert "No ratings yet" in get(sam, f"{COURSES}/{cid}").text
    assert "/rate" not in get(sam, f"{COURSES}/{cid}").text


def resource_page(web, cid):
    """The lesson page that uses the course's resource."""
    for lid in re.findall(rf'{COURSES}/{cid}\?lesson=([0-9a-f]+)"', get(web, f"{COURSES}/{cid}").text):
        page = get(web, f"{COURSES}/{cid}?lesson={lid}").text
        if f"{COURSES}/{cid}/resources/" in page or "Resource:" in page:
            return page
    raise AssertionError("no lesson uses a resource")


@pytest.mark.parametrize("stars", [0, 6, "x", None, ""])
def test_bad_or_missing_stars_show_a_message_and_save_nothing(sam, stars):
    cid = enrolled(sam)
    reply = rate(sam, cid, stars, "Hmm")
    assert reply.status_code == 200 and "Choose 1 to 5 stars." in reply.text
    assert "No ratings yet" in get(sam, f"{COURSES}/{cid}").text


def test_a_learner_rates_a_resource_used_in_the_course_and_the_owner_sees_the_comment_on_the_resource_page(sam):
    cid, rid = with_resource(sam)
    reply = rate(sam, cid, 5, "Handy docs", f"{COURSES}/{cid}/resources/{rid}/rate")
    assert reply.status_code == 303 and reply.headers["location"] == f"{COURSES}/{cid}?notice=rated"
    assert "5.0 (1)" in resource_page(sam, cid)
    bad = rate(sam, cid, 9, "", f"{COURSES}/{cid}/resources/{rid}/rate")
    assert bad.status_code == 200 and "Choose 1 to 5 stars." in bad.text
    switch(sam, "sam")
    page = get(sam, f"{RESOURCES}/{rid}/edit").text
    assert "Handy docs" in page and "Kim" in page
    assert "5.0 (1)" in get(sam, RESOURCES).text


def test_a_resource_rating_cannot_be_forged_through_the_wrong_course_or_for_a_resource_not_in_it(sam):
    cid, rid = with_resource(sam)
    other = published(sam, "Other")  # kim never joined it
    post(sam, f"{COURSES}/{other}/enrol")  # kim enrols, but it has no lesson using the resource
    assert rate(sam, other, 5, "", f"{COURSES}/{other}/resources/{rid}/rate").status_code == 404
    switch(sam, "sam")
    add_link(sam, "Private", "https://example.org/p")
    ids = {i for i in re.findall(rf"{RESOURCES}/([0-9a-f]+)/edit", get(sam, RESOURCES).text)}
    stranger = (ids - {rid}).pop()
    switch(sam, "kim")
    assert rate(sam, cid, 5, "", f"{COURSES}/{cid}/resources/{stranger}/rate").status_code == 404
    assert rate(sam, cid, 5, "", f"{COURSES}/{cid}/resources/nope/rate").status_code == 404
    switch(sam, "sam")
    assert rate(sam, cid, 5, "", f"{COURSES}/{cid}/resources/{rid}/rate").status_code == 404  # the owner
    assert "No ratings yet" in get(sam, f"{COURSES}/{cid}").text


def test_the_author_sees_comments_with_names_but_other_readers_see_only_averages(sam, admin):
    staff(admin, "lee")
    cid, rid = with_resource(sam)
    rate(sam, cid, 4, "Secret course words")
    rate(sam, cid, 3, "Secret resource words", f"{COURSES}/{cid}/resources/{rid}/rate")
    switch(sam, "lee")
    post(sam, f"{COURSES}/{cid}/enrol")
    page = get(sam, f"{COURSES}/{cid}").text
    assert "Secret course words" not in page and "Secret resource words" not in page and "Kim" not in page
    assert "4.0 (1)" in page and "3.0 (1)" in resource_page(sam, cid)
    assert "Secret resource words" not in resource_page(sam, cid)
    switch(sam, "kim")
    page = get(sam, f"{COURSES}/{cid}").text
    assert page.count("Secret course words") == 1 and "Secret resource words" in resource_page(sam, cid)  # only in her own forms
    switch(sam, "sam")
    page = get(sam, f"{COURSES}/{cid}").text
    assert "Ratings" in page and "Secret course words" in page and "Secret resource words" in page
    assert "Kim" in page and "/rate" not in page


def test_comments_are_escaped_and_keep_line_breaks(sam):
    cid, rid = with_resource(sam)
    rate(sam, cid, 5, "<script>alert(1)</script>\nsecond line")
    rate(sam, cid, 5, "<b>x</b>", f"{COURSES}/{cid}/resources/{rid}/rate")
    switch(sam, "sam")
    for path in (f"{COURSES}/{cid}", f"{RESOURCES}/{rid}/edit"):
        page = get(sam, path).text
        assert "<script>alert(1)" not in page and "<b>x</b>" not in page
    page = get(sam, f"{COURSES}/{cid}").text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;\nsecond line" in page and "white-space" not in page


def test_the_rate_routes_are_not_shadowed_by_the_generic_learning_routes(sam):
    cid = enrolled(sam)
    assert rate(sam, cid, 5).status_code == 303
    assert "5.0 (1)" in get(sam, CATALOG).text
    assert post(sam, f"{COURSES}/{cid}/rating").status_code == 404
    assert post(sam, f"{COURSES}/{cid}/rates").status_code == 404


def test_rating_routes_need_a_sign_in(admin, web):  # noqa: F811
    web.get("/login")
    for path in ("x/rate", "x/resources/y/rate"):
        assert post(web, f"{COURSES}/{path}", {"stars": "5"}).status_code in (303, 401, 403)


def test_the_admin_gets_404_on_rating_routes(admin, web):  # noqa: F811
    sign_in(web, "admin", ADMIN_PASSWORD)
    for path in ("x/rate", "x/resources/y/rate"):
        assert post(web, f"{COURSES}/{path}", {"stars": "5"}).status_code == 404


def test_rating_appears_in_the_audit_log_with_its_label(sam):
    cid = enrolled(sam)
    rate(sam, cid, 5)
    sam.cookies.clear()
    sign_in(sam, "admin", ADMIN_PASSWORD)
    page = get(sam, "/audit").text
    assert "Saved rating" in page and "Kim" in page and "Python" in page


def test_the_rating_forms_use_shared_fields_with_distinct_ids(sam):
    from tests.academy.test_learning_web import clean
    cid, rid = with_resource(sam)
    page = get(sam, f"{COURSES}/{cid}").text
    clean(page)
    used = resource_page(sam, cid)
    clean(used)
    for one in (page, used):
        assert one.count('name="stars"') == 1 and one.count('name="comment"') == 1
        assert one.count("Save rating") == 1 and "ui-form-actions" in one
    assert re.search(r'<label[^>]*for="course-stars"', page) and 'id="course-comment"' in page
    assert re.search(rf'<form[^>]*action="{COURSES}/{cid}/rate"', page)
    assert re.search(rf'<form[^>]*action="{COURSES}/{cid}/resources/{rid}/rate"', used)
    assert 'btn btn-primary ui-button' in page and "btn-sm btn-light\"><i class=\"las la-star" not in page


def test_the_authors_ratings_are_shared_tables_and_escaped(sam):
    from tests.academy.test_learning_web import clean
    cid, rid = with_resource(sam)
    rate(sam, cid, 4, "<script>alert(1)</script>")
    rate(sam, cid, 3, "<b>r</b>", f"{COURSES}/{cid}/resources/{rid}/rate")
    switch(sam, "sam")
    page = get(sam, f"{COURSES}/{cid}").text
    clean(page)
    assert "Ratings" in page and "Kim" in page and "&lt;script&gt;alert(1)" in page and "&lt;b&gt;r&lt;/b&gt;" in page
    assert "<script>alert(1)" not in page and "<b>r</b>" not in page and "<table" in page


def test_the_author_with_no_ratings_sees_an_empty_state(sam):
    cid = published(sam)
    page = get(sam, f"{COURSES}/{cid}").text
    assert "No ratings yet." in page
