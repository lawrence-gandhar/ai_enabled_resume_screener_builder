"""Enrolling, learning and progress on the Academy's pages, through the real application."""

import re

import pytest

from tests.academy.test_courses_web import COURSES, RESOURCES, lesson, make, sam  # noqa: F401
from tests.academy.test_resources_web import add_file, only_id, post, switch
from tests.academy.conftest import approve_in_database, set_status_in_database
from tests.interview_management.conftest import world  # noqa: F401  (fixture)
from tests.test_staff_auth import ADMIN_PASSWORD, admin, get, sign_in, staff, web  # noqa: F401  (fixtures and helpers)

LEARNING = "/academy"
LESSONS: dict[str, list[str]] = {}  # lesson ids per course, taken before any is marked


def published(web, title="Python", lessons=("One", "Two"), description="Learn it"):
    cid = make(web, title, description)
    for name in lessons:
        lesson(web, cid, name, f"Note of {name}")
    approve_in_database(web, cid)
    return cid


def enrolled(web, title="Python", lessons=("One", "Two")):
    """Sam publishes a course and kim enrols; kim stays signed in."""
    cid = published(web, title, lessons)
    switch(web, "kim")
    assert post(web, f"{COURSES}/{cid}/enrol").status_code == 303
    return cid


def mark(web, cid, number, action="done"):
    lid = LESSONS[cid][number] if cid in LESSONS else _ids(web, cid)[number]
    return post(web, f"{COURSES}/{cid}/lessons/{lid}/{action}")


def _ids(web, cid):
    return re.findall(rf'{COURSES}/{cid}\?lesson=([0-9a-f]+)"', get(web, f"{COURSES}/{cid}").text)


def test_a_learner_enrols_from_the_catalog_and_sees_the_course_in_my_learning(sam):
    cid = published(sam)
    switch(sam, "kim")
    assert "You have not enrolled in any course yet." in get(sam, LEARNING).text
    catalog = get(sam, "/academy/catalog").text
    assert f"{COURSES}/{cid}/enrol" in catalog and "Learners" in catalog
    reply = post(sam, f"{COURSES}/{cid}/enrol")
    assert reply.status_code == 303 and reply.headers["location"] == f"{COURSES}/{cid}?notice=enrolled"
    assert "You are enrolled." in get(sam, reply.headers["location"]).text
    page = get(sam, LEARNING).text
    assert "Python" in page and "Sam" in page and "Enrolled" in page and "0 of 2 lessons" in page
    assert f"{COURSES}/{cid}" in page and f"{COURSES}/{cid}/unenrol" in page
    assert post(sam, f"{COURSES}/{cid}/enrol").status_code == 303  # twice is harmless


def test_start_pause_resume_and_leave_show_the_right_state_and_buttons(sam):
    cid = enrolled(sam)
    page = get(sam, f"{COURSES}/{cid}").text
    assert "Enrolled" in page and f"{COURSES}/{cid}/start" in page and f"{COURSES}/{cid}/pause" not in page
    reply = post(sam, f"{COURSES}/{cid}/start")
    assert reply.headers["location"] == f"{COURSES}/{cid}?notice=started"
    page = get(sam, reply.headers["location"]).text
    assert "Course started." in page and "In progress" in page and f"{COURSES}/{cid}/pause" in page
    assert f"{COURSES}/{cid}/start" not in page and f"{COURSES}/{cid}/resume" not in page
    assert post(sam, f"{COURSES}/{cid}/pause").headers["location"] == f"{COURSES}/{cid}?notice=paused"
    page = get(sam, f"{COURSES}/{cid}?notice=paused").text
    assert "Course paused." in page and "Paused" in page and f"{COURSES}/{cid}/resume" in page
    assert "Paused" in get(sam, LEARNING).text
    assert post(sam, f"{COURSES}/{cid}/resume").headers["location"] == f"{COURSES}/{cid}?notice=resumed"
    assert "Course resumed." in get(sam, f"{COURSES}/{cid}?notice=resumed").text
    bad = post(sam, f"{COURSES}/{cid}/start")
    assert bad.status_code == 200 and "not possible" in bad.text
    assert post(sam, f"{COURSES}/{cid}/unenrol").headers["location"] == f"{COURSES}/{cid}?notice=left"
    page = get(sam, f"{COURSES}/{cid}?notice=left").text
    assert "You left the course." in page and f"{COURSES}/{cid}/enrol" in page
    assert "Python" not in get(sam, LEARNING).text.split("Courses you have enrolled in.")[1]
    assert post(sam, f"{COURSES}/{cid}/pause").status_code == 404


def test_marking_lessons_updates_progress_and_completes_the_course(sam):
    cid = enrolled(sam)
    LESSONS[cid] = _ids(sam, cid)
    reply = mark(sam, cid, 0)
    assert reply.status_code == 303 and reply.headers["location"].startswith(f"{COURSES}/{cid}?lesson=")
    for path in (f"{COURSES}/{cid}", LEARNING):
        page = get(sam, path).text
        assert "In progress" in page and "1 of 2" in page and "50%" in page
    mark(sam, cid, 0)  # twice is harmless
    assert "1 of 2" in get(sam, f"{COURSES}/{cid}").text
    mark(sam, cid, 1)
    for path in (f"{COURSES}/{cid}", LEARNING):
        page = get(sam, path).text
        assert "Completed" in page and "2 of 2" in page and "100%" in page
    assert f"{COURSES}/{cid}/pause" not in get(sam, f"{COURSES}/{cid}").text
    assert mark(sam, cid, 1, "undone").status_code == 303
    page = get(sam, f"{COURSES}/{cid}").text
    assert "In progress" in page and "1 of 2" in page and "50%" in page and "ui-content-tree__done" in page


def test_a_paused_learner_gets_a_message_instead_of_marking(sam):
    cid = enrolled(sam)
    post(sam, f"{COURSES}/{cid}/start")
    ids = _ids(sam, cid)
    post(sam, f"{COURSES}/{cid}/pause")
    reply = post(sam, f"{COURSES}/{cid}/lessons/{ids[0]}/done")
    assert reply.status_code == 200 and "Resume the course before marking lessons done." in reply.text
    assert "0 of 2" in get(sam, f"{COURSES}/{cid}").text


def test_the_learner_keeps_the_course_and_its_resource_after_the_author_unpublishes_it_but_not_after_leaving(sam):
    add_file(sam, "Handbook")
    rid = only_id(get(sam, RESOURCES).text)
    cid = make(sam)
    lesson(sam, cid, "Read", "", rid)
    approve_in_database(sam, cid)
    switch(sam, "kim")
    post(sam, f"{COURSES}/{cid}/enrol")
    switch(sam, "sam")
    set_status_in_database(sam, cid, "unpublished")
    switch(sam, "kim")
    page = get(sam, f"{COURSES}/{cid}")
    assert page.status_code == 200 and "unpublished" in page.text.lower()
    assert get(sam, f"{RESOURCES}/{rid}/download").status_code == 200
    assert "Python" in get(sam, LEARNING).text
    post(sam, f"{COURSES}/{cid}/unenrol")
    assert get(sam, f"{COURSES}/{cid}").status_code == 404
    assert get(sam, f"{RESOURCES}/{rid}/download").status_code == 404


def test_the_author_cannot_enrol_and_sees_no_learning_controls(sam):
    cid = published(sam)
    page = get(sam, f"{COURSES}/{cid}").text
    assert "/enrol" not in page and "/lessons/" not in page.replace(f"{COURSES}/{cid}/edit", "")
    reply = post(sam, f"{COURSES}/{cid}/enrol")
    assert reply.status_code == 200 and "You cannot enrol in your own course." in reply.text
    assert "You have not enrolled in any course yet." in get(sam, LEARNING).text


def test_a_draft_or_unknown_course_cannot_be_enrolled_in(sam):
    cid = make(sam)
    lesson(sam, cid)
    switch(sam, "kim")
    assert post(sam, f"{COURSES}/{cid}/enrol").status_code == 404
    assert post(sam, f"{COURSES}/nothing/enrol").status_code == 404
    switch(sam, "sam")
    reply = post(sam, f"{COURSES}/{cid}/enrol")
    assert reply.status_code == 200 and "own course" in reply.text


def test_one_learner_cannot_touch_another_learners_enrolment(sam, admin):
    staff(admin, "lee")
    cid = enrolled(sam)
    ids = _ids(sam, cid)
    mark(sam, cid, 0)
    switch(sam, "lee")  # a published course is readable but lee is not enrolled
    for action in ("start", "pause", "resume", "unenrol"):
        assert post(sam, f"{COURSES}/{cid}/{action}").status_code == 404
    assert post(sam, f"{COURSES}/{cid}/lessons/{ids[0]}/done").status_code == 404
    assert post(sam, f"{COURSES}/{cid}/lessons/{ids[1]}/undone").status_code == 404
    page = get(sam, f"{COURSES}/{cid}").text
    assert "0 of" not in page and "Undo" not in page and f"{COURSES}/{cid}/enrol" in page
    assert "You have not enrolled in any course yet." in get(sam, LEARNING).text
    switch(sam, "kim")
    assert "1 of 2" in get(sam, f"{COURSES}/{cid}").text


def test_a_lesson_from_another_course_gives_404_when_marking(sam):
    first, second = enrolled(sam, "First"), None
    switch(sam, "sam")
    second = published(sam, "Second")
    switch(sam, "kim")
    post(sam, f"{COURSES}/{second}/enrol")
    foreign = _ids(sam, second)[0]
    assert post(sam, f"{COURSES}/{first}/lessons/{foreign}/done").status_code == 404
    assert post(sam, f"{COURSES}/{first}/lessons/nothing/done").status_code == 404
    assert "0 of 2" in get(sam, f"{COURSES}/{second}").text


def test_a_course_with_learners_cannot_be_deleted_and_the_page_says_why(sam):
    cid = enrolled(sam)
    switch(sam, "sam")
    reply = post(sam, f"{COURSES}/{cid}/delete")  # approved: in the catalog, so not deletable at all
    assert reply.status_code == 200 and "This course cannot be edited in its current status." in reply.text
    set_status_in_database(sam, cid, "unpublished")
    reply = post(sam, f"{COURSES}/{cid}/delete")
    assert reply.status_code == 200 and "Learners are enrolled in this course, so it cannot be deleted." in reply.text
    assert get(sam, f"{COURSES}/{cid}/edit").status_code == 200
    switch(sam, "kim")
    post(sam, f"{COURSES}/{cid}/unenrol")
    switch(sam, "sam")
    reply = post(sam, f"{COURSES}/{cid}/delete")
    assert reply.status_code == 204 and reply.headers["hx-redirect"] == "/academy/created?notice=deleted"
    assert get(sam, f"{COURSES}/{cid}").status_code == 404


def test_the_catalog_shows_learners_and_the_enrolled_marker(sam):
    cid = published(sam)
    switch(sam, "kim")
    assert "Enrolled" not in get(sam, "/academy/catalog").text
    post(sam, f"{COURSES}/{cid}/enrol")
    page = get(sam, "/academy/catalog").text
    assert "Enrolled" in page and f"{COURSES}/{cid}/enrol" not in page and f"{COURSES}/{cid}" in page
    assert re.search(r"<td>\s*2\s*</td>\s*<td>\s*1\s*</td>", page)  # lessons, then learners
    switch(sam, "sam")
    assert "Python" not in get(sam, "/academy/catalog").text


@pytest.mark.parametrize("path", [LEARNING])
def test_learning_routes_need_a_sign_in(admin, web, path):  # noqa: F811
    reply = get(web, path)
    assert reply.status_code == 303 and reply.headers["location"].startswith("/login")


def test_learning_posts_need_a_sign_in(admin, web):  # noqa: F811
    web.get("/login")
    for action in ("enrol", "start", "pause", "resume", "unenrol", "lessons/y/done", "lessons/y/undone"):
        assert post(web, f"{COURSES}/x/{action}").status_code in (303, 401, 403)


def test_the_admin_sees_an_empty_my_learning_and_404_on_ids(admin, web):  # noqa: F811
    sign_in(web, "admin", ADMIN_PASSWORD)
    assert "You have not enrolled in any course yet." in get(web, LEARNING).text
    for action in ("enrol", "start", "pause", "resume", "unenrol", "lessons/y/done", "lessons/y/undone"):
        assert post(web, f"{COURSES}/x/{action}").status_code == 404


def test_enrolment_actions_appear_in_the_audit_log_with_labels(sam):
    cid = enrolled(sam)
    post(sam, f"{COURSES}/{cid}/start")
    post(sam, f"{COURSES}/{cid}/pause")
    post(sam, f"{COURSES}/{cid}/resume")
    post(sam, f"{COURSES}/{cid}/unenrol")
    sam.cookies.clear()
    sign_in(sam, "admin", ADMIN_PASSWORD)
    page = get(sam, "/audit").text
    for label in ("Enrolled in course", "Started course", "Paused course", "Resumed course", "Left course"):
        assert label in page
    assert "Kim" in page


def test_titles_and_notes_stay_escaped_on_the_learning_pages(sam):
    cid = make(sam, "<b>Bold</b>", "<i>d</i>")
    lesson(sam, cid, "<u>L</u>", "<script>alert(1)</script>")
    approve_in_database(sam, cid)
    switch(sam, "kim")
    post(sam, f"{COURSES}/{cid}/enrol")
    for path in (LEARNING, f"{COURSES}/{cid}", "/academy/catalog"):
        page = get(sam, path).text
        assert "<b>Bold</b>" not in page and "<script>alert(1)" not in page and "<u>L</u>" not in page
        assert "&lt;b&gt;Bold&lt;/b&gt;" in page


def _owned_and_joined(web):
    """Sam owns a published course with one lesson; kim is enrolled. Returns (course id, lesson id)."""
    cid = published(web, lessons=("One",))
    lid = re.findall(rf'{COURSES}/{cid}/edit\?lesson=([0-9a-f]+)"', get(web, f"{COURSES}/{cid}/edit").text)[0]
    switch(web, "kim")
    post(web, f"{COURSES}/{cid}/enrol")
    return cid, lid


def _plain(page):
    """The page body without its per-request tokens."""
    return re.sub(r"[0-9A-Za-z_-]{20,}(?=\")", "", page.split("<main", 1)[-1])


def _owner_state(web, cid):
    switch(web, "sam")
    page = get(web, f"{COURSES}/{cid}/edit").text
    switch(web, "kim")
    return tuple(_plain(text) for text in (page, get(web, LEARNING).text))


def test_a_learner_gets_404_on_every_owner_route_of_someone_elses_course(sam):
    cid, lid = _owned_and_joined(sam)
    before = _owner_state(sam, cid)
    base = f"{COURSES}/{cid}"
    data = {"title": "Hacked", "description": "x", "note": "x", "resource_id": "", "direction": "up"}
    for path in (f"{base}/delete", base, f"{base}/lessons",
                 f"{base}/lessons/{lid}", f"{base}/lessons/{lid}/delete", f"{base}/lessons/{lid}/move"):
        assert post(sam, path, data).status_code == 404, path
    assert get(sam, f"{base}/edit").status_code == 404
    assert _owner_state(sam, cid) == before and "Hacked" not in before[0]


def test_unknown_actions_on_the_generic_learning_routes_give_404(sam):
    cid, lid = _owned_and_joined(sam)
    base = f"{COURSES}/{cid}"
    for path in (f"{base}/edit", f"{base}/publish2", f"{base}/x", f"{base}/lessons/{lid}/x",
                 f"{base}/lessons/{lid}/edit"):
        # /edit and a lesson's /edit are real GET pages, so a POST there is refused as 405 rather than reaching the learning routes
        assert post(sam, path).status_code == (405 if path.endswith("/edit") else 404), path


def test_a_learner_cannot_delete_a_course_they_are_enrolled_in_even_if_it_is_unpublished(sam):
    cid, _ = _owned_and_joined(sam)
    switch(sam, "sam")
    set_status_in_database(sam, cid, "unpublished")
    switch(sam, "kim")
    assert post(sam, f"{COURSES}/{cid}/delete").status_code == 404
    switch(sam, "sam")
    page = get(sam, f"{COURSES}/{cid}/edit").text
    assert "Publish" not in page
    switch(sam, "kim")
    assert get(sam, f"{COURSES}/{cid}").status_code == 200


def htmx(web, path, data=None):
    return web.post(path, data=data or {}, headers={"x-csrftoken": web.cookies.get("app_csrftoken"),
                                                     "HX-Request": "true"}, follow_redirects=False)


def clean(page, ids=True):
    """The shared-component rules every converted page keeps."""
    assert "style=" not in page and not re.search(r"\son[a-z]+=", page) and "text-bg-" not in page
    assert page.count("<table") <= page.count('class="ui-table"')  # empty tables render no <table>
    assert 'class="badge' not in page and "data-confirm" not in page
    found = re.findall(r'\sid="([^"]+)"', page)
    assert len(found) == len(set(found)), sorted(i for i in found if found.count(i) > 1)
    for target in re.findall(r'<label[^>]*\sfor="([^"]+)"', page):
        assert target in found, target


def icon(page, title):
    return re.search(rf'<(?:a|button)[^>]*ui-table__action[^>]*title="{title}" aria-label="{title}"[^>]*>', page)


def test_catalog_and_my_learning_are_shared_tables_with_icon_actions(sam):
    cid = published(sam)
    switch(sam, "kim")
    page = get(sam, "/academy/catalog").text
    clean(page)
    assert "<td>Python" not in page and icon(page, "Open") and icon(page, "Enrol")
    assert re.search(rf'title="Enrol"[^>]*hx-post="{COURSES}/{cid}/enrol"', page, re.S)
    assert "btn btn-sm btn-light\"><i" not in page and "Enrol</button>" not in page
    reply = htmx(sam, f"{COURSES}/{cid}/enrol")
    assert reply.status_code == 204 and reply.headers["hx-redirect"] == f"{COURSES}/{cid}?notice=enrolled"
    page = get(sam, "/academy/catalog").text
    clean(page)
    assert "Enrolled" in page and icon(page, "Open") and not icon(page, "Enrol")
    page = get(sam, LEARNING).text
    clean(page)
    assert icon(page, "Open") and icon(page, "Leave") and "Enrolled" in page and "0 of 2 lessons" in page
    assert re.search(rf'title="Leave"[^>]*hx-post="{COURSES}/{cid}/unenrol"[^>]*hx-confirm', page, re.S)
    assert "<progress" not in page and "Leave</button>" not in page


def test_empty_catalog_and_my_learning_show_their_empty_states(sam):
    for path, text in (("/academy/catalog", "No courses are published yet."),
                       (LEARNING, "You have not enrolled in any course yet.")):
        page = get(sam, path).text
        clean(page)
        assert text in page and "<table" not in page


def test_leaving_from_my_learning_redirects_and_refuses_a_stranger(sam):
    cid = enrolled(sam)
    reply = htmx(sam, f"{COURSES}/{cid}/unenrol")
    assert reply.status_code == 204 and reply.headers["hx-redirect"] == f"{COURSES}/{cid}?notice=left"
    assert "Python" not in get(sam, LEARNING).text.split("Courses you have enrolled in.")[1]
    assert htmx(sam, f"{COURSES}/{cid}/unenrol").status_code == 404


def test_enrolling_in_your_own_course_by_htmx_is_refused_with_a_message(sam):
    cid = published(sam)
    reply = htmx(sam, f"{COURSES}/{cid}/enrol")
    assert reply.status_code == 200 and reply.headers["hx-reswap"] == "none"
    assert "You cannot enrol in your own course." in reply.text and "<html" not in reply.text


def test_a_paused_learner_marking_by_htmx_is_refused_with_a_message(sam):
    cid = enrolled(sam)
    post(sam, f"{COURSES}/{cid}/start")
    ids = _ids(sam, cid)
    post(sam, f"{COURSES}/{cid}/pause")
    reply = htmx(sam, f"{COURSES}/{cid}/lessons/{ids[0]}/done")
    assert reply.status_code == 200 and reply.headers["hx-reswap"] == "none"
    assert "Resume the course before marking lessons done." in reply.text
    assert htmx(sam, f"{COURSES}/{cid}/start").headers["hx-reswap"] == "none"


def test_a_lesson_page_marks_done_ticks_the_outline_and_links_its_neighbours(sam):
    cid = enrolled(sam)
    first, second = _ids(sam, cid)
    address = f"{COURSES}/{cid}?lesson={first}"
    page = get(sam, address).text
    clean(page)
    assert f'hx-post="{COURSES}/{cid}/lessons/{first}/done"' in page and "ui-content-tree__done" not in page
    assert "Next<" in page and "Previous<" not in page
    reply = htmx(sam, f"{COURSES}/{cid}/lessons/{first}/done")
    assert reply.status_code == 204 and reply.headers["hx-redirect"] == address
    page = get(sam, address).text
    assert f'hx-post="{COURSES}/{cid}/lessons/{first}/undone"' in page and "ui-content-tree__done" in page
    assert "Previous<" in get(sam, f"{COURSES}/{cid}?lesson={second}").text
    assert "1 of 2 lessons" in get(sam, f"{COURSES}/{cid}").text
    assert htmx(sam, f"{COURSES}/{cid}/lessons/{first}/undone").status_code == 204
    assert "ui-content-tree__done" not in get(sam, address).text
    assert get(sam, f"{COURSES}/{cid}?lesson=nothing").status_code == 404


def test_the_course_page_has_header_buttons_for_enrol_leave_and_edit(sam):
    cid = published(sam)
    page = get(sam, f"{COURSES}/{cid}").text
    clean(page)
    assert f'href="{COURSES}/{cid}/edit"' in page and "ui-button" in page and "/enrol" not in page
    switch(sam, "kim")
    page = get(sam, f"{COURSES}/{cid}").text
    clean(page)
    assert re.search(rf'<button[^>]*btn-primary ui-button[^>]*hx-post="{COURSES}/{cid}/enrol"', page, re.S)
    assert f"{COURSES}/{cid}/edit" not in page
    post(sam, f"{COURSES}/{cid}/enrol")
    page = get(sam, f"{COURSES}/{cid}").text
    assert re.search(rf'hx-post="{COURSES}/{cid}/start"', page) and re.search(rf'hx-post="{COURSES}/{cid}/unenrol"', page)
    assert f"{COURSES}/{cid}/enrol" not in page
    assert "Back</a>" in page and 'href="/academy/catalog"' in page


def test_lesson_resources_open_in_a_new_tab_or_download(sam):
    add_file(sam, "Handbook")
    rid = only_id(get(sam, RESOURCES).text)
    from tests.academy.test_resources_web import add_link
    add_link(sam, "Docs", "https://example.org/docs")
    cid = make(sam)
    lesson(sam, cid, "Read", "", rid)
    links = [i for i in re.findall(rf"{RESOURCES}/([0-9a-f]+)/edit", get(sam, RESOURCES).text) if i != rid]
    lesson(sam, cid, "Browse", "", links[0])
    approve_in_database(sam, cid)
    switch(sam, "kim")
    first, second = _ids(sam, cid)
    page = get(sam, f"{COURSES}/{cid}?lesson={first}").text
    clean(page)
    assert f'href="{RESOURCES}/{rid}/download"' in page and "Handbook" in page
    assert "Mark done" not in page  # not enrolled: nothing to mark
    page = get(sam, f"{COURSES}/{cid}?lesson={second}").text
    assert 'href="https://example.org/docs" target="_blank" rel="noopener noreferrer"' in page and "Docs" in page


def test_the_course_page_stays_escaped_and_clean_for_a_reviewer_view(sam):
    cid = make(sam, "<script>x</script>", "<script>d</script>")
    lesson(sam, cid, "<script>l</script>", "<script>n</script>")
    page = get(sam, f"{COURSES}/{cid}").text
    clean(page)
    assert "<script>x" not in page and "<script>l" not in page and "<script>n" not in page and "<script>d" not in page
