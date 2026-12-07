"""The Academy's Create Course, Course Catalog and course pages, through the real application."""

import re

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.modules.academy.models import Category

from tests.academy.test_resources_web import BASE as RESOURCES, add_file, add_link, only_id, post, switch
from tests.academy.conftest import approve_in_database, page_content, set_status_in_database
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


def options(page):
    """The category picker's (id, label) options on a page."""
    select = re.search(r'<select[^>]*name="category_id".*?</select>', page, re.S).group(0)
    return re.findall(r'<option value="([^"]*)"( selected)?>([^<]*)</option>', select)


def general(web):
    """The seeded General category's ID, read from the Create Course picker."""
    return next(value for value, _, label in options(get(web, f"{COURSES}/new").text) if label == "General")


def add_category(admin, name, parent_id="", active=True):  # noqa: F811
    engine = create_engine(admin.world.settings.database_url.get_secret_value().replace("+aiosqlite", ""))
    with Session(engine) as session:
        category = Category(name=name, parent_id=parent_id, active=active)
        session.add(category)
        session.commit()
        return category.id


def make(web, title="Python", description="Learn it"):
    reply = post(web, COURSES, {"title": title, "description": description, "category_id": general(web)})
    assert reply.status_code == 303
    return reply.headers["location"].removesuffix("/edit").rsplit("/", 1)[1]


def lesson(web, cid, title="One", note="A note", resource=""):
    return post(web, f"{COURSES}/{cid}/lessons", {"title": title, "content": page_content(note, resource)})


def lesson_ids(web, cid):
    return re.findall(rf'{COURSES}/{cid}/edit\?lesson=([0-9a-f]+)"', get(web, f"{COURSES}/{cid}/edit").text)


def lesson_page(web, cid, number=0, edit=False):
    """The page of one lesson, read or edit, picked from the outline."""
    page = f"{COURSES}/{cid}" + ("/edit" if edit else "")
    lid = re.findall(rf'{page}\?lesson=([0-9a-f]+)"', get(web, page).text)[number]
    return get(web, f"{page}?lesson={lid}").text


def test_a_staff_member_creates_a_course_adds_lessons_and_sees_it_approved(sam):
    reply = post(sam, COURSES, {"title": "Python", "description": "Learn it", "category_id": general(sam)})
    assert reply.status_code == 303 and reply.headers["location"].endswith("/edit")
    cid = reply.headers["location"].removesuffix("/edit").rsplit("/", 1)[1]
    created = get(sam, "/academy/created").text
    assert "Python" in created and "Draft" in created and f"{COURSES}/{cid}" in created
    add_link(sam, "Docs")
    rid = only_id(get(sam, RESOURCES).text)
    assert lesson(sam, cid, "First", "Intro").status_code == 303
    assert lesson(sam, cid, "Second", "", rid).headers["location"].startswith(f"{COURSES}/{cid}/edit?lesson=")
    page = get(sam, f"{COURSES}/{cid}/edit").text
    assert page.index("First") < page.index("Second") and "Draft" in page
    approve_in_database(sam, cid)
    page = get(sam, f"{COURSES}/{cid}/edit").text
    assert "Approved" in page and "Publish" not in page
    assert "Approved" in get(sam, "/academy/created").text


def test_a_draft_is_invisible_to_others_and_published_shows_in_the_catalog(sam):
    cid = make(sam)
    lesson(sam, cid)
    switch(sam, "kim")
    assert get(sam, f"{COURSES}/{cid}").status_code == 404
    assert get(sam, f"{COURSES}/{cid}/edit").status_code == 404
    assert "Python" not in get(sam, "/academy/catalog").text
    switch(sam, "sam")
    approve_in_database(sam, cid)
    assert "Python" not in get(sam, "/academy/catalog").text
    switch(sam, "kim")
    page = get(sam, "/academy/catalog").text
    assert "Python" in page and "Sam" in page and "Learn it" in page and f"{COURSES}/{cid}" in page
    view = get(sam, f"{COURSES}/{cid}")
    assert view.status_code == 200 and "Edit" not in view.text.split("Learn it")[1]
    assert "A note" in lesson_page(sam, cid)
    assert get(sam, f"{COURSES}/{cid}/edit").status_code == 404


def test_an_unpublished_course_is_hidden_again(sam):
    cid = make(sam)
    lesson(sam, cid)
    approve_in_database(sam, cid)
    assert "Publish" not in get(sam, f"{COURSES}/{cid}/edit").text
    set_status_in_database(sam, cid, "unpublished")
    assert post(sam, f"{COURSES}/{cid}/publish").status_code == 404 and post(sam, f"{COURSES}/{cid}/unpublish").status_code == 404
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
    assert "Python" in page and "Hacked" not in page and "A note" in lesson_page(sam, cid, edit=True) and len(lesson_ids(sam, cid)) == 1


def test_a_lesson_resource_can_be_downloaded_by_a_reader_of_the_published_course_only(sam):
    add_file(sam, "Handbook")
    rid = only_id(get(sam, RESOURCES).text)
    cid = make(sam)
    lesson(sam, cid, "Read", "", rid)
    switch(sam, "kim")
    assert get(sam, f"{RESOURCES}/{rid}/download").status_code == 404
    switch(sam, "sam")
    approve_in_database(sam, cid)
    switch(sam, "kim")
    assert get(sam, f"{RESOURCES}/{rid}/download").status_code == 200
    assert f"{RESOURCES}/{rid}/download" in lesson_page(sam, cid)
    switch(sam, "sam")
    set_status_in_database(sam, cid, "unpublished")
    switch(sam, "kim")
    assert get(sam, f"{RESOURCES}/{rid}/download").status_code == 404


def test_a_link_lesson_opens_its_address_safely(sam):
    add_link(sam, "Docs", "https://example.org/a")
    rid = only_id(get(sam, RESOURCES).text)
    cid = make(sam)
    lesson(sam, cid, "Read", "", rid)
    tag = re.search(r'<a [^>]*href="https://example.org/a"[^>]*>', lesson_page(sam, cid)).group(0)
    assert 'target="_blank"' in tag and 'rel="noopener noreferrer"' in tag


def test_a_resource_used_in_a_lesson_cannot_be_deleted_and_the_page_says_why(sam):
    add_link(sam, "Docs")
    rid = only_id(get(sam, RESOURCES).text)
    cid = make(sam)
    lesson(sam, cid, "Read", "", rid)
    reply = post(sam, f"{RESOURCES}/{rid}/delete")
    assert reply.status_code == 200 and "This resource is used in a lesson." in reply.text
    assert reply.headers["hx-reswap"] == "none" and "hx-redirect" not in reply.headers
    assert "Docs" in get(sam, RESOURCES).text


def test_deleting_the_last_lesson_of_an_approved_course_shows_a_message(sam):
    cid = make(sam)
    lesson(sam, cid)
    approve_in_database(sam, cid)
    lid = lesson_ids(sam, cid)[0]
    reply = post(sam, f"{COURSES}/{cid}/lessons/{lid}/delete")
    assert reply.status_code == 200 and "An approved course needs at least one lesson." in reply.text
    assert reply.headers["hx-reswap"] == "none" and "hx-redirect" not in reply.headers
    assert len(lesson_ids(sam, cid)) == 1
    bad = lesson(sam, cid, "", "")
    assert bad.status_code == 200 and "Give the lesson a title." in bad.text


def test_a_course_that_is_under_review_refuses_every_edit_with_a_message(sam):
    cid = make(sam)
    lesson(sam, cid)
    lid = lesson_ids(sam, cid)[0]
    set_status_in_database(sam, cid, "submitted")
    refused = "This course cannot be edited in its current status."
    for path, data in ((f"{COURSES}/{cid}", {"title": "X", "description": "", "category_id": general(sam)}),
                       (f"{COURSES}/{cid}/lessons", {"title": "N", "note": "n", "resource_id": ""}),
                       (f"{COURSES}/{cid}/lessons/{lid}", {"title": "N", "note": "n", "resource_id": ""}),
                       (f"{COURSES}/{cid}/lessons/{lid}/delete", {}),
                       (f"{COURSES}/{cid}/lessons/{lid}/move", {"direction": "down"}),
                       (f"{COURSES}/{cid}/delete", {})):
        reply = post(sam, path, data)
        assert reply.status_code == 200 and refused in reply.text, path


def test_lesson_order_controls_work(sam):
    cid = make(sam)
    for title in ("A1", "B2", "C3"):
        lesson(sam, cid, title)
    first, second, _ = lesson_ids(sam, cid)

    def order():
        page = get(sam, f"{COURSES}/{cid}/edit").text
        return sorted(("A1", "B2", "C3"), key=page.index)

    moved = f"{COURSES}/{cid}/edit?lesson={first}&notice=saved"
    for direction, expected in (("down", ["B2", "A1", "C3"]), ("up", ["A1", "B2", "C3"]), ("up", ["A1", "B2", "C3"])):
        reply = post(sam, f"{COURSES}/{cid}/lessons/{first}/move", {"direction": direction})
        assert reply.status_code == 204 and reply.headers["hx-redirect"] == moved
        assert order() == expected
    reply = post(sam, f"{COURSES}/{cid}/lessons/{second}/delete")
    assert reply.status_code == 204 and reply.headers["hx-redirect"] == f"{COURSES}/{cid}/edit?notice=saved"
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


def test_notes_and_titles_are_escaped_and_both_note_lines_show_without_a_white_space_style(sam):
    cid = make(sam, "<script>x</script>", "<b>bold</b>")
    lesson(sam, cid, "<i>t</i>", "line one\nline two <script>y</script>")
    for page in (get(sam, f"{COURSES}/{cid}").text, get(sam, f"{COURSES}/{cid}/edit").text,
                 get(sam, "/academy/created").text):
        assert "&lt;script&gt;x" in page and "<script>x</script>" not in page and "<script>y</script>" not in page
        assert "<b>bold</b>" not in page and "<i>t</i>" not in page
    editing = lesson_page(sam, cid, edit=True)  # the editor gets the text as JSON inside an attribute
    assert "<script>y</script>" not in editing and "<i>t</i>" not in editing
    view = lesson_page(sam, cid)
    assert "&lt;script&gt;y" in view and "<script>y</script>" not in view and "<i>t</i>" not in view
    assert "line one" in view and "line two" in view and "white-space" not in view


def test_creating_and_editing_a_course_need_a_title_and_deleting_works(sam):
    bad = post(sam, COURSES, {"title": " ", "description": "", "category_id": general(sam)})
    assert bad.status_code == 200 and "Give the course a title." in bad.text
    cid = make(sam)
    bad = post(sam, f"{COURSES}/{cid}", {"title": "", "description": "", "category_id": general(sam)})
    assert bad.status_code == 200 and "Give the course a title." in bad.text
    ok = post(sam, f"{COURSES}/{cid}", {"title": "Renamed", "description": "New text",
                                         "category_id": general(sam)})
    assert ok.headers["location"] == f"{COURSES}/{cid}/edit?notice=saved"
    assert "Renamed" in get(sam, f"{COURSES}/{cid}/edit").text
    reply = post(sam, f"{COURSES}/{cid}/delete")
    assert reply.status_code == 204 and reply.headers["hx-redirect"] == "/academy/created?notice=deleted"
    assert "Course deleted." in get(sam, reply.headers["hx-redirect"]).text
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
    refused = post(web, COURSES, {"title": "T", "description": ""})  # the Admin may create, with a category
    assert refused.status_code == 200 and "Choose an active category" in refused.text


def test_course_actions_appear_in_the_audit_log_with_labels(admin, web):  # noqa: F811
    staff(admin, "sam")
    sign_in(web, "sam", SECRET)
    cid = make(web)
    post(web, f"{COURSES}/{cid}", {"title": "Python", "description": "x", "category_id": general(web)})
    lesson(web, cid)
    post(web, f"{COURSES}/{cid}/delete")
    web.cookies.clear()
    sign_in(web, "admin", ADMIN_PASSWORD)
    page = get(web, "/audit").text
    for label in ("Created course", "Changed course", "Deleted course",
                  "Changed lessons"):
        assert label in page
    assert "Sam" in page


def test_create_course_page_offers_only_selectable_categories(admin, sam):  # noqa: F811
    tech = add_category(admin, "Tech")
    add_category(admin, "Python", tech)
    add_category(admin, "Retired", active=False)
    labels = [label for _, _, label in options(get(sam, f"{COURSES}/new").text)]
    assert labels == ["General", "Tech / Python"]


def test_creating_a_course_without_a_category_shows_the_message(sam):
    bad = post(sam, COURSES, {"title": "Kept title", "description": "Kept text"})
    assert bad.status_code == 200 and "Choose an active category for the course." in bad.text
    assert "Kept title" in bad.text and "Kept text" in bad.text
    assert "Kept title" not in get(sam, "/academy/created").text


def test_creating_in_an_inactive_category_shows_the_message_and_keeps_the_values(admin, sam):  # noqa: F811
    off = add_category(admin, "Off", active=False)
    bad = post(sam, COURSES, {"title": "Kept title", "description": "Kept text", "category_id": off})
    assert bad.status_code == 200 and "Choose an active category for the course." in bad.text
    assert "Kept title" in bad.text and "Kept text" in bad.text
    assert "Kept title" not in get(sam, "/academy/created").text


def test_my_courses_shows_each_status_with_its_label_and_category(admin, sam):  # noqa: F811
    tech = add_category(admin, "Tech")
    python = add_category(admin, "Python", tech)
    post(sam, COURSES, {"title": "Draft one", "description": "", "category_id": python})
    live = make(sam, "Live one")
    lesson(sam, live)
    approve_in_database(sam, live)
    rows = re.findall(r"<tr>.*?</tr>", get(sam, "/academy/created").text, re.S)
    draft = next(row for row in rows if "Draft one" in row)
    approved = next(row for row in rows if "Live one" in row)
    assert "Tech / Python" in draft and "Draft" in draft
    assert "General" in approved and "Approved" in approved


def test_edit_page_preselects_the_current_category(admin, sam):  # noqa: F811
    other = add_category(admin, "Other")
    cid = make(sam)
    post(sam, f"{COURSES}/{cid}", {"title": "Python", "description": "", "category_id": other})
    selected = [label for _, chosen, label in options(get(sam, f"{COURSES}/{cid}/edit").text) if chosen]
    assert selected == ["Other"]


def test_a_hand_made_post_with_a_foreign_category_id_gets_the_message_not_a_500(sam):
    bad = post(sam, COURSES, {"title": "T", "description": "", "category_id": "not-a-category"})
    assert bad.status_code == 200 and "Choose an active category for the course." in bad.text
    cid = make(sam)
    bad = post(sam, f"{COURSES}/{cid}", {"title": "T", "description": "", "category_id": "not-a-category"})
    assert bad.status_code == 200 and "Choose an active category for the course." in bad.text
    missing = post(sam, f"{COURSES}/{cid}", {"title": "T", "description": ""})
    assert missing.status_code == 200 and "Choose an active category for the course." in missing.text


def no_old_markup(page):
    assert "style=" not in page and "onsubmit" not in page and "data-confirm" not in page
    assert not re.search(r"<[^>]* on\w+=", page) and 'class="badge' not in page


def test_create_course_page_uses_the_shared_form_and_table(sam):
    cid = make(sam, "<script>x</script>")
    lesson(sam, cid)
    page = get(sam, "/academy/created").text
    no_old_markup(page)
    assert page.count("<table") == 1 and "ui-table" in page and "&lt;script&gt;" in page
    assert 'hx-get="/academy/courses/new"' in page and 'hx-target="#panel-body"' in page and "Add course" in page
    assert "Add a course" not in page and 'name="category_id"' not in page  # the form is in the side panel
    panel = get(sam, f"{COURSES}/new").text
    assert "<html" not in panel and 'hx-post="/academy/courses"' in panel and 'hx-target="#panel-body"' in panel
    assert re.search(r'<button type="submit" class="btn btn-primary ui-button"><i class="las la-plus"></i>Create course</button>', panel)
    for name in ("title", "description", "category_id"):
        assert f'name="{name}"' in panel
    row = next(r for r in re.findall(r"<tr>.*?</tr>", page, re.S) if "script" in r)
    assert re.search(r'<span class="ui-badge ui-badge--\w+">Draft</span>', row)
    for label in ("Open", "View"):
        assert f'title="{label}" aria-label="{label}"' in row
    assert f'href="{COURSES}/{cid}/edit"' in row and "Edit</a>" not in row


def test_the_create_panel_refuses_in_place_and_redirects_by_header_when_saved(sam):
    bad = htmx_post(sam, COURSES, {"title": "Kept", "description": "", "category_id": ""})
    assert bad.status_code == 200 and "<html" not in bad.text and "Kept" in bad.text
    assert "Choose an active category for the course." in bad.text
    ok = htmx_post(sam, COURSES, {"title": "Made", "description": "", "category_id": general(sam)})
    assert ok.status_code == 204 and ok.headers["hx-redirect"].endswith("/edit")
    assert "Made" in get(sam, "/academy/created").text


def test_create_course_page_shows_the_latest_feedback_and_the_empty_state(admin, sam):  # noqa: F811
    assert "You have not created any course yet." in get(sam, "/academy/created").text
    cid = make(sam)
    lesson(sam, cid)
    htmx_post(sam, f"{COURSES}/{cid}/move", {"action": "submit"})
    assert "Latest feedback" in get(sam, "/academy/created").text


def test_edit_page_is_built_from_shared_components(sam):
    add_link(sam, "Docs")
    rid = only_id(get(sam, RESOURCES).text)
    cid = make(sam)
    lesson(sam, cid, "First", "<b>n</b>", rid)
    lesson(sam, cid, "Second")
    page = get(sam, f"{COURSES}/{cid}/edit").text
    no_old_markup(page)
    for card in ("Details", "History", "Course overview"):
        assert card in page
    assert "Save changes" in page and "Save lesson" not in page and "<table" not in page
    assert f'hx-get="{COURSES}/{cid}/lessons/new"' in page and 'hx-target="#panel-body"' in page  # the form is in the side panel
    assert f'hx-get="{COURSES}/{cid}/topics/new"' in page
    first = lesson_page(sam, cid, edit=True)
    no_old_markup(first)
    assert "ui-block-editor" in first and "<b>n</b>" not in first and "Docs" in first and "Save changes" not in first
    for label in ("Edit", "Move up", "Move down", "Delete"):
        assert f'title="{label}" aria-label="{label}"' in first
    assert f'hx-get="{COURSES}/{cid}/lessons/' in first and f'hx-post="{COURSES}/{cid}/lessons/' in first and "hx-confirm" in first
    up, down = [v for v in re.findall(r"""hx-vals='([^']*)'""", first) if "direction" in v]
    assert '"direction": "up"' in up and '"direction": "down"' in down
    assert f'hx-post="{COURSES}/{cid}/delete"' in page and 'hx-confirm="Delete this course and its lessons?"' in page
    assert 'hx-post="' + f'{COURSES}/{cid}/move"' in page and "Submit for review" in page


def test_edit_page_header_buttons_follow_the_status(sam):
    cid = make(sam)
    lesson(sam, cid)
    page = get(sam, f"{COURSES}/{cid}/edit").text
    assert "Submit for review" in page and "Withdraw" not in page
    assert htmx_post(sam, f"{COURSES}/{cid}/move", {"action": "submit"}).status_code == 204
    page = get(sam, f"{COURSES}/{cid}/edit").text
    no_old_markup(page)
    assert "Withdraw</button>" in page and "Submit for review</button>" not in page and "Delete course" not in page
    assert "<table" not in page and "Add a lesson" not in page


def htmx_post(web, path, data=None):
    return web.post(path, data=data or {}, headers={"x-csrftoken": web.cookies.get("app_csrftoken"),
                                                     "HX-Request": "true"}, follow_redirects=False)


def test_submit_and_withdraw_from_the_header_answer_by_htmx_redirect_or_message(sam):
    cid = make(sam)
    reply = htmx_post(sam, f"{COURSES}/{cid}/move", {"action": "submit"})
    assert reply.status_code == 200 and reply.headers["hx-reswap"] == "none" and "hx-redirect" not in reply.headers
    lesson(sam, cid)
    reply = htmx_post(sam, f"{COURSES}/{cid}/move", {"action": "submit"})
    assert reply.status_code == 204 and reply.headers["hx-redirect"] == f"{COURSES}/{cid}/edit?notice=submit"
    assert "Submitted for review." in get(sam, reply.headers["hx-redirect"]).text
    reply = htmx_post(sam, f"{COURSES}/{cid}/move", {"action": "approve"})
    assert reply.status_code == 200 and "That is not possible for this course now." in reply.text
    reply = htmx_post(sam, f"{COURSES}/{cid}/move", {"action": "withdraw"})
    assert reply.headers["hx-redirect"] == f"{COURSES}/{cid}/edit?notice=withdraw"


def test_a_lesson_is_edited_in_the_side_panel_and_a_failed_save_keeps_the_values(sam):
    cid = make(sam)
    lesson(sam, cid, "First", "Keep me")
    lid = lesson_ids(sam, cid)[0]
    assert "Save lesson" not in get(sam, f"{COURSES}/{cid}/edit").text
    panel = get(sam, f"{COURSES}/{cid}/lessons/{lid}/edit").text
    assert "<html" not in panel and "Save lesson" in panel and f'hx-post="{COURSES}/{cid}/lessons/{lid}"' in panel
    assert 'hx-target="#panel-body"' in panel and 'value="First"' in panel
    bad = post(sam, f"{COURSES}/{cid}/lessons/{lid}", {"title": ""})
    assert bad.status_code == 200 and "Give the lesson a title." in bad.text
    assert "Save lesson" in bad.text and "<html" not in bad.text
    ok = htmx_post(sam, f"{COURSES}/{cid}/lessons/{lid}", {"title": "Renamed"})
    assert ok.status_code == 204 and ok.headers["hx-redirect"] == f"{COURSES}/{cid}/edit?lesson={lid}&notice=saved"
    assert "Renamed" in get(sam, f"{COURSES}/{cid}/edit").text
    assert "Keep me" in lesson_page(sam, cid)  # renaming leaves the page's content


def test_a_failed_add_keeps_the_values_in_the_add_card(sam):
    cid = make(sam)
    bad = post(sam, f"{COURSES}/{cid}/lessons", {"title": "Typed title", "content": "nonsense"})
    assert bad.status_code == 200 and "something in it is not allowed" in bad.text
    assert "Typed title" in bad.text


def test_kim_gets_404_for_the_row_actions_in_the_new_style(sam):
    cid = make(sam)
    lesson(sam, cid)
    lid = lesson_ids(sam, cid)[0]
    switch(sam, "kim")
    for path, data in ((f"{COURSES}/{cid}/lessons/{lid}/move", {"direction": "up"}),
                       (f"{COURSES}/{cid}/lessons/{lid}/delete", {}), (f"{COURSES}/{cid}/delete", {}),
                       (f"{COURSES}/{cid}/move", {"action": "submit"})):
        assert htmx_post(sam, path, data).status_code == 404, path


def test_every_id_on_the_edit_page_and_its_panels_is_unique_and_every_label_points_at_one(sam):
    cid = make(sam)
    lesson(sam, cid, "First", "Keep me")
    lid = lesson_ids(sam, cid)[0]
    pages = (get(sam, f"{COURSES}/{cid}/edit").text, get(sam, f"{COURSES}/{cid}/lessons/new").text,
             get(sam, f"{COURSES}/{cid}/lessons/{lid}/edit").text)
    for page in pages:
        ids = re.findall(r'\sid="([^"]*)"', page)
        assert len(ids) == len(set(ids)), sorted(i for i in ids if ids.count(i) > 1)
        for target in re.findall(r'<label[^>]*\sfor="([^"]*)"', page):
            assert target in ids, target
    for name in ("title", "topic_id"):
        assert pages[1].count(f'name="{name}"') == 1 and pages[2].count(f'name="{name}"') == 1


def test_the_lesson_panels_are_the_authors_only_and_closed_to_unknown_lessons(sam, admin):  # noqa: F811
    cid, other = make(sam), make(sam, "Other")
    lesson(sam, other, "Elsewhere")
    foreign = lesson_ids(sam, other)[0]
    for address in (f"{COURSES}/{cid}/lessons/nope/edit", f"{COURSES}/{cid}/lessons/{foreign}/edit"):
        assert get(sam, address).status_code == 404
    sign_in(sam, "kim", SECRET)
    for address in (f"{COURSES}/{cid}/lessons/new", f"{COURSES}/{other}/lessons/{foreign}/edit"):
        assert get(sam, address).status_code == 404  # not the author
    sign_in(sam, "sam", SECRET)
    lesson(sam, cid, "One")
    set_status_in_database(sam, cid, "in_review")
    locked = get(sam, f"{COURSES}/{cid}/lessons/new")
    assert locked.headers.get("hx-reswap") == "none" and "cannot be edited" in locked.text
