"""The Admin's Academy pages (courses, unpublish and republish, dashboard, person page), through the real application."""

import re


from tests.academy.test_courses_web import COURSES, htmx_post, lesson, make, sam  # noqa: F401
from tests.academy.test_learning_web import LESSONS, _ids, enrolled, mark, published
from tests.academy.test_ratings_web import rate
from tests.academy.test_resources_web import post, switch
from tests.academy.conftest import set_status_in_database
from tests.interview_management.conftest import world  # noqa: F401  (fixture)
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
    page = get(sam, ADMIN).text.split('id="courses-table"', 1)[1]  # the table, not the filter form
    assert "Python" in page and "Draft one" in page and f"{ADMIN}/{cid}" in page
    assert "Sam" in page and "Approved" in page and "Draft" in page
    assert "4.0 (1)" in page and "Unpublish" not in page and "Lessons" in page and "Learners" in page


def test_the_admin_list_has_an_empty_state(sam):
    as_admin(sam)
    assert "No courses have been created yet." in get(sam, ADMIN).text


def test_the_admin_list_no_longer_offers_and_the_old_routes_no_longer_accept_unpublish_and_republish(sam):
    cid = published(sam)
    as_admin(sam)
    table = get(sam, ADMIN).text.split('id="courses-table"', 1)[1]
    assert "Unpublish" not in table and "Republish" not in table
    assert post(sam, f"{ADMIN}/{cid}/unpublish").status_code == 404
    assert post(sam, f"{ADMIN}/{cid}/republish").status_code == 404


def test_an_enrolled_learner_keeps_the_unpublished_course(sam):
    cid = enrolled(sam)
    set_status_in_database(sam, cid, "unpublished")
    as_admin(sam)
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


def test_staff_get_403_on_every_admin_academy_route_and_signed_out_requests_go_to_login(sam):
    cid = published(sam)
    for path in (ADMIN, f"{ADMIN}/{cid}"):
        assert get(sam, path).status_code == 403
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


def submitted(web, title="Python"):
    """A course by sam with a lesson, submitted; the Admin is signed in afterwards."""
    cid = make(web, title)
    lesson(web, cid)
    assert htmx_post(web, f"{COURSES}/{cid}/move", {"action": "submit"}).status_code == 204
    as_admin(web)
    return cid


def admin_move(web, cid, action, feedback=""):
    return htmx_post(web, f"{ADMIN}/{cid}/move", {"action": action, "feedback": feedback})


def reviewer_options(page):
    """The (id, name) options of the Assign select."""
    select = re.search(r'<select[^>]*name="reviewer_id".*?</select>', page, re.S).group(0)
    return re.findall(r'<option value="([^"]+)"[^>]*>([^<]*)</option>', select)


def no_old_markup(page):
    assert "style=" not in page and "onsubmit" not in page and "data-confirm" not in page
    assert not re.search(r"<[^>]* on\w+=", page) and 'class="badge' not in page


def card(page, title):
    """The markup of one card of the page, from its heading to the next card."""
    return re.search(rf'<h2[^>]*>{title}</h2>(.*?)(?=<h2|\Z)', page, re.S).group(1)


def test_admin_course_page_shows_review_reviewers_availability_and_history_cards(sam):
    cid = submitted(sam)
    page = get(sam, f"{ADMIN}/{cid}").text
    for heading in ("Review", "Reviewers", "Availability", "History", "Learners", "Ratings", "Lessons"):
        assert f">{heading}<" in page
    assert page.count('name="feedback"') == 1
    assert 'type="date"' in page and 'name="starts_on"' in page and 'name="ends_on"' in page
    assert "Submit for review: Draft" in page and "No reviewers" in page


def test_admin_course_page_is_built_from_shared_components(sam):
    cid = submitted(sam)
    page = get(sam, f"{ADMIN}/{cid}").text
    no_old_markup(page)
    assert page.count("<table") == 1  # the one lesson; learners, reviewers and ratings show their empty states
    assert 'name="_csrf_token"' not in page.split("</header>", 1)[1].split('class="ui-card"', 1)[1]  # HTMX adds the token
    ids = re.findall(r'\sid="([^"]*)"', page)
    assert len(ids) == len(set(ids)), sorted(i for i in ids if ids.count(i) > 1)
    for target in re.findall(r'<label[^>]*\sfor="([^"]*)"', page):
        assert target in ids, target
    review = re.search(r'<form[^>]*hx-post="' + f"{ADMIN}/{cid}" + r'/move".*?</form>', page, re.S).group(0)
    assert 'hx-swap="none"' in review and re.search(r'<label[^>]*for="review-feedback"', review)
    assert re.search(r'<textarea[^>]*id="review-feedback"[^>]*name="feedback"', review)
    for key, label in (("start_review", "Start review"), ("approve", "Approve"), ("request_changes", "Request changes")):
        assert (f'<button type="submit" name="action" value="{key}" class="btn btn-light ui-button">'
                f"{label}</button>") in review
    assert 'class="ui-form-actions"' in review
    dates = re.search(r'<form[^>]*hx-post="' + f"{ADMIN}/{cid}" + r'/dates".*?</form>', page, re.S).group(0)
    assert 'hx-swap="none"' in dates and re.search(r'<label[^>]*for="starts_on"', dates)
    assert re.search(r'<label[^>]*for="ends_on"', dates) and 'class="btn btn-primary ui-button"' in dates
    assert "Save dates" in dates
    assign = re.search(r'<form[^>]*hx-post="' + f"{ADMIN}/{cid}" + r'/reviewers".*?</form>', page, re.S).group(0)
    assert re.search(r'<label[^>]*for="reviewer_id"', assign) and 'class="btn btn-primary ui-button"' in assign
    assert "Nobody has enrolled yet." in page and "No reviewers are assigned." in page and "No ratings yet." in page


def test_admin_course_tables_for_learners_reviewers_lessons_and_ratings(sam, admin):  # noqa: F811
    cid = enrolled(sam)
    rate(sam, cid, 4, "<script>alert(1)</script>")
    as_admin(sam)
    kim = dict((n, r) for r, n in reviewer_options(get(sam, f"{ADMIN}/{cid}").text))["Kim"]
    htmx_post(sam, f"{ADMIN}/{cid}/reviewers", {"reviewer_id": kim})
    page = get(sam, f"{ADMIN}/{cid}").text
    no_old_markup(page)
    assert page.count("<table") == 4 and "<ul" not in page and "<ol" not in page
    learners = card(page, "Learners")
    assert re.search(r'<span class="ui-badge ui-badge--\w+">[A-Za-z ]+</span>', learners) and "0 of 2" in learners
    for column in ("Name", "State", "Progress"):
        assert f">{column}</th>" in learners
    reviewers = card(page, "Reviewers")
    assert "Kim" in reviewers and 'title="Remove" aria-label="Remove"' in reviewers
    assert f'hx-post="{ADMIN}/{cid}/reviewers/{kim}/remove"' in reviewers and "hx-confirm=" in reviewers
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;alert(1)&lt;/script&gt;" in card(page, "Ratings")
    lessons = card(page, "Lessons")
    assert "One" in lessons and "Two" in lessons
    assert 'name="reviewer_id"' not in reviewers  # Kim is the only candidate and is taken


def test_admin_approves_a_submitted_course_and_it_reaches_the_catalog(sam):
    cid = submitted(sam)
    reply = admin_move(sam, cid, "approve")
    assert reply.status_code == 204 and reply.headers["hx-redirect"].startswith(f"{ADMIN}/{cid}?notice=")
    page = get(sam, reply.headers["hx-redirect"]).text
    assert "Course approved." in page and "Approve: Submitted" in page
    switch(sam, "kim")
    assert "Python" in get(sam, "/academy/catalog").text


def test_admin_start_review_hold_and_resume_and_feedback_is_kept(sam):
    cid = submitted(sam)
    assert admin_move(sam, cid, "start_review").headers["hx-redirect"] == f"{ADMIN}/{cid}?notice=start_review"
    assert admin_move(sam, cid, "hold", "Wait").headers["hx-redirect"] == f"{ADMIN}/{cid}?notice=hold"
    assert "Wait" in get(sam, f"{ADMIN}/{cid}").text
    assert admin_move(sam, cid, "resume_review").headers["hx-redirect"] == f"{ADMIN}/{cid}?notice=resume_review"
    changes = admin_move(sam, cid, "request_changes", "Add a quiz")
    assert changes.headers["hx-redirect"] == f"{ADMIN}/{cid}?notice=request_changes"
    assert "Add a quiz" in get(sam, f"{ADMIN}/{cid}").text


def test_admin_unpublish_needs_feedback_and_republish_restores_it(sam):
    cid = published(sam)
    as_admin(sam)
    refused = admin_move(sam, cid, "unpublish", " ")
    assert refused.status_code == 200 and "Write feedback for the author first." in refused.text
    assert refused.headers["hx-reswap"] == "none" and "hx-redirect" not in refused.headers
    assert admin_move(sam, cid, "unpublish", "Out of date").status_code == 204
    page = get(sam, f"{ADMIN}/{cid}").text
    assert "Out of date" in page and ">Republish</button>" in page
    assert admin_move(sam, cid, "republish").status_code == 204
    switch(sam, "kim")
    assert "Python" in get(sam, "/academy/catalog").text


def test_admin_assigns_and_removes_a_reviewer_and_cannot_assign_the_author(sam):
    cid = submitted(sam)
    page = get(sam, f"{ADMIN}/{cid}").text
    names = dict((name, rid) for rid, name in reviewer_options(page))
    assert "Kim" in names and "Sam" not in names
    kim = names["Kim"]
    reply = htmx_post(sam, f"{ADMIN}/{cid}/reviewers", {"reviewer_id": kim})
    assert reply.status_code == 204 and reply.headers["hx-redirect"] == f"{ADMIN}/{cid}?notice=assigned"
    page = get(sam, f"{ADMIN}/{cid}").text
    assert "Reviewer assigned." in get(sam, reply.headers["hx-redirect"]).text
    assert f"{ADMIN}/{cid}/reviewers/{kim}/remove" in page and 'name="reviewer_id"' not in page
    refused = htmx_post(sam, f"{ADMIN}/{cid}/reviewers", {"reviewer_id": "nobody"})
    assert refused.status_code == 200 and "Choose another staff member as reviewer." in refused.text
    assert refused.headers["hx-reswap"] == "none"
    author = htmx_post(sam, f"{ADMIN}/{cid}/reviewers", {"reviewer_id": staff_id(sam, "sam")})
    assert author.status_code == 200 and "Choose another staff member as reviewer." in author.text
    removed = htmx_post(sam, f"{ADMIN}/{cid}/reviewers/{kim}/remove")
    assert removed.status_code == 204 and removed.headers["hx-redirect"] == f"{ADMIN}/{cid}?notice=removed"
    assert "Reviewer removed." in get(sam, removed.headers["hx-redirect"]).text
    assert f"{ADMIN}/{cid}/reviewers/{kim}/remove" not in get(sam, f"{ADMIN}/{cid}").text


def staff_id(web, name):
    """A staff member's participant ID, read from the Admin's staff list."""
    people = get(web, "/learning/staff").text
    return re.search(r'/learning/staff/([0-9a-f]+)"[^>]*>', people.split(name.title())[1]).group(1)


def test_admin_sets_dates_and_an_end_before_the_start_shows_the_message(sam):
    cid = published(sam)
    as_admin(sam)
    reply = htmx_post(sam, f"{ADMIN}/{cid}/dates", {"starts_on": "2030-01-05", "ends_on": "2030-02-01"})
    assert reply.status_code == 204 and reply.headers["hx-redirect"] == f"{ADMIN}/{cid}?notice=dates"
    page = get(sam, f"{ADMIN}/{cid}").text
    assert 'value="2030-01-05"' in page and 'value="2030-02-01"' in page
    assert "Availability saved." in get(sam, reply.headers["hx-redirect"]).text
    refused = htmx_post(sam, f"{ADMIN}/{cid}/dates", {"starts_on": "2030-03-01", "ends_on": "2030-02-01"})
    assert refused.status_code == 200 and "The end date cannot be before the start date." in refused.text
    assert refused.headers["hx-reswap"] == "none" and "hx-redirect" not in refused.headers
    garbled = htmx_post(sam, f"{ADMIN}/{cid}/dates", {"starts_on": "soon", "ends_on": ""})
    assert garbled.status_code == 200 and "The end date cannot be before the start date." not in garbled.text
    assert "Enter dates as year-month-day." in garbled.text and "ui-toast--danger" in garbled.text
    assert garbled.headers["hx-reswap"] == "none"
    assert htmx_post(sam, f"{ADMIN}/{cid}/dates", {"starts_on": "", "ends_on": ""}).status_code == 204
    assert 'value="2030' not in get(sam, f"{ADMIN}/{cid}").text


def test_admin_move_with_a_wrong_status_is_refused_and_unknown_course_is_404(sam):
    cid = submitted(sam)
    refused = admin_move(sam, cid, "republish")
    assert refused.status_code == 200 and "That is not possible for this course now." in refused.text
    assert refused.headers["hx-reswap"] == "none"
    assert admin_move(sam, cid, "nonsense").status_code == 200
    assert admin_move(sam, "nope", "approve").status_code == 404
    assert htmx_post(sam, f"{ADMIN}/nope/reviewers", {"reviewer_id": "x"}).status_code == 404
    assert htmx_post(sam, f"{ADMIN}/nope/reviewers/x/remove").status_code == 404
    assert htmx_post(sam, f"{ADMIN}/nope/dates", {"starts_on": "", "ends_on": ""}).status_code == 404


def test_staff_get_403_on_every_new_admin_route(sam):
    cid = published(sam)
    for path, data in ((f"{ADMIN}/{cid}/move", {"action": "unpublish", "feedback": "x"}),
                       (f"{ADMIN}/{cid}/reviewers", {"reviewer_id": "x"}),
                       (f"{ADMIN}/{cid}/reviewers/x/remove", {}),
                       (f"{ADMIN}/{cid}/dates", {"starts_on": "", "ends_on": ""})):
        assert htmx_post(sam, path, data).status_code == 403


def test_admin_page_escapes_feedback_and_names(sam):
    cid = published(sam, "<b>Bold</b>")
    as_admin(sam)
    admin_move(sam, cid, "unpublish", "<script>alert(1)</script>")
    page = get(sam, f"{ADMIN}/{cid}").text
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert "<b>Bold</b>" not in page


def test_course_list_has_no_inline_actions(sam):
    cid = submitted(sam)
    page = get(sam, ADMIN).text.split('id="courses-table"', 1)[1]
    assert "<form" not in page and "Approve" not in page and f"{ADMIN}/{cid}/move" not in page


def test_admin_moves_appear_in_the_audit_log_with_labels(sam):
    cid = submitted(sam)
    admin_move(sam, cid, "approve")
    admin_move(sam, cid, "unpublish", "Old")
    page = get(sam, "/audit").text
    assert "Approved course" in page and "Unpublished course" in page and "Python" in page


def test_the_courses_page_lists_columns_through_the_table_and_the_filter_fields(sam):
    cid = published(sam, "Python")
    as_admin(sam)
    page = get(sam, ADMIN).text
    assert 'class="ui-page-header__title">Courses</h1>' in page
    assert "Course Management" not in page and "Academy courses" not in page
    for column in ("Title", "Author", "Category", "Status", "Availability", "Lessons", "Learners", "Rating"):
        assert f">{column}</th>" in page
    table = page.split('id="courses-table"', 1)[1]
    assert "General" in table and 'title="Open"' in table and "ui-table__action" in table
    assert f'href="{ADMIN}/{cid}"' in table and "badge" in table
    form = re.search(r'<form[^>]*method="get".*?</form>', page, re.S).group(0)
    for name in ("q", "status", "category", "author", "waiting"):
        assert f'name="{name}"' in form
    assert 'type="checkbox"' not in form and 'class="btn btn-primary ui-button"' in form
    assert "Waiting for review" in form and "Clear" in form and "btn btn-light ui-button" in form
    assert "Approved" in form and "Sam" in form and 'class="ui-field"' in form and "f_q" not in page
    assert "<option value=\"1\"" in form


def test_the_filter_fields_keep_their_values(sam):
    published(sam, "Python")
    as_admin(sam)
    page = get(sam, f"{ADMIN}?q=pyth&waiting=1").text
    form = re.search(r'<form[^>]*method="get".*?</form>', page, re.S).group(0)
    assert 'value="pyth"' in form and re.search(r'<option value="1" selected>', form)


def test_filtered_urls_narrow_the_list_and_unknown_ids_give_an_empty_list(sam):
    published(sam, "Python")
    make(sam, "Draft one")
    as_admin(sam)
    narrowed = get(sam, f"{ADMIN}?q=draft").text
    assert "Draft one" in narrowed and "Python</td>" not in narrowed
    assert "Draft one</td>" not in get(sam, f"{ADMIN}?waiting=1").text
    for query in ("status=nope", "category=nope", "author=nope"):
        reply = get(sam, f"{ADMIN}?{query}")
        assert reply.status_code == 200 and "No courses match." in reply.text and "Python</td>" not in reply.text


def htmx(web, path):
    return web.post(path, headers={"x-csrftoken": web.cookies.get("app_csrftoken"), "hx-request": "true"},
                    follow_redirects=False)


def test_the_admin_deletes_a_course_without_learners_and_is_refused_with_learners(sam):
    cid = published(sam, "Python")
    switch(sam, "kim")
    post(sam, f"{COURSES}/{cid}/enrol")
    as_admin(sam)
    refused = htmx(sam, f"{ADMIN}/{cid}/delete")
    assert refused.status_code == 200 and "unpublish" in refused.text.lower()
    assert refused.headers["hx-reswap"] == "none" and "hx-redirect" not in refused.headers
    assert get(sam, f"{ADMIN}/{cid}").status_code == 200
    switch(sam, "sam")
    free = published(sam, "Go", ("One",))
    as_admin(sam)
    reply = htmx(sam, f"{ADMIN}/{free}/delete")
    assert reply.status_code == 204 and reply.headers["hx-redirect"] == f"{ADMIN}?notice=deleted"
    assert "Course deleted." in get(sam, reply.headers["hx-redirect"]).text
    assert get(sam, f"{ADMIN}/{free}").status_code == 404
    assert htmx(sam, f"{ADMIN}/nope/delete").status_code == 404


def test_staff_get_403_on_delete_and_titles_are_escaped(sam):
    cid = make(sam, "<script>alert(1)</script>")
    assert post(sam, f"{ADMIN}/{cid}/delete").status_code == 403
    as_admin(sam)
    page = get(sam, ADMIN).text
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page


def test_delete_is_a_header_button_with_an_htmx_confirm_and_no_card_or_inline_handler(sam):
    cid = published(sam, "Python")
    as_admin(sam)
    page = get(sam, f"{ADMIN}/{cid}").text
    assert f'hx-post="{ADMIN}/{cid}/delete"' in page and 'hx-swap="none"' in page
    assert 'hx-confirm="Delete this course? This cannot be undone."' in page
    assert "la-trash" in page and "Delete course" in page and "onsubmit" not in page
    assert f'action="{ADMIN}/{cid}/delete"' not in page and "data-confirm=\"Delete this course" not in page
    assert ">Delete course</h" not in page and "Deleting removes" not in page


def test_the_admin_dashboard_has_no_staff_learning_heading_and_its_tiles_follow_the_academy(sam):
    as_admin(sam)
    page = get(sam, "/").text
    assert "Staff Learning" not in page
    positions = [page.index(f'ui-tile__label">{label}<') for label in
                 ("Completions", "Staff members", "Staff tests taken", "Staff passed", "Average rating this month")]
    assert positions == sorted(positions)
