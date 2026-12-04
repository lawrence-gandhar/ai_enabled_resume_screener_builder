"""The Academy's Created Courses, Catalog and course pages, through the real application."""

import re

import pytest

from tests.academy.test_resources_web import BASE as RESOURCES, add_file, add_link, only_id, post, switch
from tests.interview_management.conftest import world  # noqa: F401  (fixture)
from tests.interview_management.test_portal import SECRET
from tests.test_staff_auth import ADMIN_PASSWORD, admin, get, sign_in, staff, web  # noqa: F401  (fixtures and helpers)

COURSES = "/academy/courses"


@pytest.fixture
def sam(admin, web):  # noqa: F811
    staff(admin, "sam")
    staff(admin, "kim")
    sign_in(web, "sam", SECRET)
    return web


def make(web, title="Python", description="Learn it"):
    reply = post(web, COURSES, {"title": title, "description": description})
    assert reply.status_code == 303
    return reply.headers["location"].removesuffix("/edit").rsplit("/", 1)[1]


def lesson(web, cid, title="One", note="A note", resource=""):
    return post(web, f"{COURSES}/{cid}/lessons", {"title": title, "note": note, "resource_id": resource})


def lesson_ids(web, cid):
    return re.findall(rf"{COURSES}/{cid}/lessons/([0-9a-f]+)/delete", get(web, f"{COURSES}/{cid}/edit").text)


def test_a_staff_member_creates_a_course_adds_lessons_and_publishes_it(sam):
    reply = post(sam, COURSES, {"title": "Python", "description": "Learn it"})
    assert reply.status_code == 303 and reply.headers["location"].endswith("/edit")
    cid = reply.headers["location"].removesuffix("/edit").rsplit("/", 1)[1]
    created = get(sam, "/academy/created").text
    assert "Python" in created and "Draft" in created and f"{COURSES}/{cid}" in created
    add_link(sam, "Docs")
    rid = only_id(get(sam, RESOURCES).text)
    assert lesson(sam, cid, "First", "Intro").status_code == 303
    assert lesson(sam, cid, "Second", "", rid).headers["location"] == f"{COURSES}/{cid}/edit?notice=saved"
    page = get(sam, f"{COURSES}/{cid}/edit").text
    assert page.index("First") < page.index("Second") and "Draft" in page
    assert post(sam, f"{COURSES}/{cid}/publish").headers["location"] == f"{COURSES}/{cid}/edit?notice=published"
    page = get(sam, f"{COURSES}/{cid}/edit?notice=published").text
    assert "Published" in page and "Published." in page
    assert "Published" in get(sam, "/academy/created").text


def test_a_draft_is_invisible_to_others_and_published_shows_in_the_catalog(sam):
    cid = make(sam)
    lesson(sam, cid)
    switch(sam, "kim")
    assert get(sam, f"{COURSES}/{cid}").status_code == 404
    assert get(sam, f"{COURSES}/{cid}/edit").status_code == 404
    assert "Python" not in get(sam, "/academy/catalog").text
    switch(sam, "sam")
    post(sam, f"{COURSES}/{cid}/publish")
    assert "Python" not in get(sam, "/academy/catalog").text
    switch(sam, "kim")
    page = get(sam, "/academy/catalog").text
    assert "Python" in page and "Sam" in page and "Learn it" in page and f"{COURSES}/{cid}" in page
    view = get(sam, f"{COURSES}/{cid}")
    assert view.status_code == 200 and "A note" in view.text and "Edit" not in view.text.split("Learn it")[1]
    assert get(sam, f"{COURSES}/{cid}/edit").status_code == 404


def test_unpublishing_hides_it_again(sam):
    cid = make(sam)
    lesson(sam, cid)
    post(sam, f"{COURSES}/{cid}/publish")
    reply = post(sam, f"{COURSES}/{cid}/unpublish")
    assert reply.headers["location"] == f"{COURSES}/{cid}/edit?notice=unpublished"
    assert "Unpublished." in get(sam, reply.headers["location"]).text
    switch(sam, "kim")
    assert get(sam, f"{COURSES}/{cid}").status_code == 404
    assert "Python" not in get(sam, "/academy/catalog").text


def test_kim_cannot_edit_publish_delete_or_change_lessons_of_sams_course(sam):
    cid = make(sam)
    lesson(sam, cid)
    lid = lesson_ids(sam, cid)[0]
    switch(sam, "kim")
    for path, data in [(f"{COURSES}/{cid}", {"title": "Hacked", "description": ""}), (f"{COURSES}/{cid}/publish", {}),
                       (f"{COURSES}/{cid}/unpublish", {}), (f"{COURSES}/{cid}/delete", {}),
                       (f"{COURSES}/{cid}/lessons", {"title": "X", "note": "y", "resource_id": ""}),
                       (f"{COURSES}/{cid}/lessons/{lid}", {"title": "X", "note": "y", "resource_id": ""}),
                       (f"{COURSES}/{cid}/lessons/{lid}/delete", {}),
                       (f"{COURSES}/{cid}/lessons/{lid}/move", {"direction": "down"})]:
        assert post(sam, path, data).status_code == 404, path
    assert get(sam, f"{COURSES}/{cid}/edit").status_code == 404
    switch(sam, "sam")
    page = get(sam, f"{COURSES}/{cid}/edit").text
    assert "Python" in page and "Hacked" not in page and page.count("A note") >= 1 and len(lesson_ids(sam, cid)) == 1


def test_a_lesson_resource_can_be_downloaded_by_a_reader_of_the_published_course_only(sam):
    add_file(sam, "Handbook")
    rid = only_id(get(sam, RESOURCES).text)
    cid = make(sam)
    lesson(sam, cid, "Read", "", rid)
    switch(sam, "kim")
    assert get(sam, f"{RESOURCES}/{rid}/download").status_code == 404
    switch(sam, "sam")
    post(sam, f"{COURSES}/{cid}/publish")
    switch(sam, "kim")
    assert get(sam, f"{RESOURCES}/{rid}/download").status_code == 200
    assert f"{RESOURCES}/{rid}/download" in get(sam, f"{COURSES}/{cid}").text
    switch(sam, "sam")
    post(sam, f"{COURSES}/{cid}/unpublish")
    switch(sam, "kim")
    assert get(sam, f"{RESOURCES}/{rid}/download").status_code == 404


def test_a_link_lesson_opens_its_address_safely(sam):
    add_link(sam, "Docs", "https://example.org/a")
    rid = only_id(get(sam, RESOURCES).text)
    cid = make(sam)
    lesson(sam, cid, "Read", "", rid)
    tag = re.search(r'<a [^>]*href="https://example.org/a"[^>]*>', get(sam, f"{COURSES}/{cid}").text).group(0)
    assert 'target="_blank"' in tag and 'rel="noopener noreferrer"' in tag


def test_a_resource_used_in_a_lesson_cannot_be_deleted_and_the_page_says_why(sam):
    add_link(sam, "Docs")
    rid = only_id(get(sam, RESOURCES).text)
    cid = make(sam)
    lesson(sam, cid, "Read", "", rid)
    reply = post(sam, f"{RESOURCES}/{rid}/delete")
    assert reply.status_code == 200 and "This resource is used in a lesson." in reply.text and "Docs" in reply.text
    assert "Docs" in get(sam, RESOURCES).text


def test_publishing_without_lessons_and_deleting_the_last_published_lesson_show_a_message(sam):
    cid = make(sam)
    reply = post(sam, f"{COURSES}/{cid}/publish")
    assert reply.status_code == 200 and "Add at least one lesson before publishing." in reply.text
    lesson(sam, cid)
    post(sam, f"{COURSES}/{cid}/publish")
    lid = lesson_ids(sam, cid)[0]
    reply = post(sam, f"{COURSES}/{cid}/lessons/{lid}/delete")
    assert reply.status_code == 200 and "A published course needs at least one lesson." in reply.text
    assert len(lesson_ids(sam, cid)) == 1
    bad = lesson(sam, cid, "", "")
    assert bad.status_code == 200 and "Give the lesson a title and a note or a resource." in bad.text


def test_lesson_order_controls_work(sam):
    cid = make(sam)
    for title in ("A1", "B2", "C3"):
        lesson(sam, cid, title)
    first, second, _ = lesson_ids(sam, cid)

    def order():
        page = get(sam, f"{COURSES}/{cid}/edit").text
        return sorted(("A1", "B2", "C3"), key=page.index)

    assert post(sam, f"{COURSES}/{cid}/lessons/{first}/move", {"direction": "down"}).status_code == 303
    assert order() == ["B2", "A1", "C3"]
    assert post(sam, f"{COURSES}/{cid}/lessons/{first}/move", {"direction": "up"}).status_code == 303
    assert order() == ["A1", "B2", "C3"]
    assert post(sam, f"{COURSES}/{cid}/lessons/{first}/move", {"direction": "up"}).status_code == 303
    assert order() == ["A1", "B2", "C3"]
    assert post(sam, f"{COURSES}/{cid}/lessons/{second}/delete").status_code == 303
    assert len(lesson_ids(sam, cid)) == 2 and "B2" not in get(sam, f"{COURSES}/{cid}/edit").text


def test_a_lesson_cannot_use_somebody_elses_resource_or_belong_to_another_course(sam):
    add_link(sam, "Mine")
    switch(sam, "kim")
    add_link(sam, "Kims")
    kims = only_id(get(sam, RESOURCES).text)
    switch(sam, "sam")
    cid, other = make(sam), make(sam, "Other")
    reply = lesson(sam, cid, "Bad", "", kims)
    assert reply.status_code == 200 and "Choose one of your own resources." in reply.text
    assert lesson_ids(sam, cid) == []
    lesson(sam, other, "Elsewhere")
    foreign = lesson_ids(sam, other)[0]
    for path, data in [(f"{COURSES}/{cid}/lessons/{foreign}", {"title": "X", "note": "y", "resource_id": ""}),
                       (f"{COURSES}/{cid}/lessons/{foreign}/delete", {}),
                       (f"{COURSES}/{cid}/lessons/{foreign}/move", {"direction": "down"})]:
        assert post(sam, path, data).status_code == 404
    assert lesson_ids(sam, other) == [foreign]


def test_notes_and_titles_are_escaped_and_line_breaks_survive(sam):
    cid = make(sam, "<script>x</script>", "<b>bold</b>")
    lesson(sam, cid, "<i>t</i>", "line one\nline two <script>y</script>")
    for page in (get(sam, f"{COURSES}/{cid}").text, get(sam, f"{COURSES}/{cid}/edit").text,
                 get(sam, "/academy/created").text):
        assert "&lt;script&gt;" in page and "<script>x</script>" not in page and "<script>y</script>" not in page
        assert "<b>bold</b>" not in page and "<i>t</i>" not in page
    view = get(sam, f"{COURSES}/{cid}").text
    assert "line one" in view and "line two" in view and "white-space: pre-line" in view


def test_creating_and_editing_a_course_need_a_title_and_deleting_works(sam):
    bad = post(sam, COURSES, {"title": " ", "description": ""})
    assert bad.status_code == 200 and "Give the course a title." in bad.text
    cid = make(sam)
    bad = post(sam, f"{COURSES}/{cid}", {"title": "", "description": ""})
    assert bad.status_code == 200 and "Give the course a title." in bad.text
    ok = post(sam, f"{COURSES}/{cid}", {"title": "Renamed", "description": "New text"})
    assert ok.headers["location"] == f"{COURSES}/{cid}/edit?notice=saved"
    assert "Renamed" in get(sam, f"{COURSES}/{cid}/edit").text
    reply = post(sam, f"{COURSES}/{cid}/delete")
    assert reply.headers["location"] == "/academy/created?notice=deleted"
    assert "Course deleted." in get(sam, reply.headers["location"]).text
    assert get(sam, f"{COURSES}/{cid}").status_code == 404
    assert "Course created." in get(sam, "/academy/created?notice=created").text


@pytest.mark.parametrize("path", ["/academy/created", "/academy/catalog", f"{COURSES}/x", f"{COURSES}/x/edit"])
def test_course_routes_need_a_sign_in(admin, web, path):  # noqa: F811
    reply = get(web, path)
    assert reply.status_code == 303 and reply.headers["location"].startswith("/login")


def test_course_posts_need_a_sign_in(admin, web):  # noqa: F811
    web.get("/login")
    for path in (COURSES, f"{COURSES}/x", f"{COURSES}/x/publish", f"{COURSES}/x/lessons"):
        assert post(web, path).status_code in (303, 401, 403)


def test_the_admin_sees_empty_course_lists_and_404_on_ids(admin, web):  # noqa: F811
    sign_in(web, "admin", ADMIN_PASSWORD)
    assert "You have not created any course yet." in get(web, "/academy/created").text
    assert "No courses are published yet." in get(web, "/academy/catalog").text
    assert get(web, f"{COURSES}/x").status_code == 404
    assert get(web, f"{COURSES}/x/edit").status_code == 404
    assert post(web, COURSES, {"title": "T", "description": ""}).status_code == 404


def test_course_actions_appear_in_the_audit_log_with_labels(admin, web):  # noqa: F811
    staff(admin, "sam")
    sign_in(web, "sam", SECRET)
    cid = make(web)
    post(web, f"{COURSES}/{cid}", {"title": "Python", "description": "x"})
    lesson(web, cid)
    post(web, f"{COURSES}/{cid}/publish")
    post(web, f"{COURSES}/{cid}/unpublish")
    post(web, f"{COURSES}/{cid}/delete")
    web.cookies.clear()
    sign_in(web, "admin", ADMIN_PASSWORD)
    page = get(web, "/audit").text
    for label in ("Created course", "Changed course", "Published course", "Unpublished course", "Deleted course",
                  "Changed lessons"):
        assert label in page
    assert "Sam" in page
