"""The staff pages, through the real application: sign in as staff, take tests, review, download."""

import asyncio
import re
from html import unescape

from ai_kit.files import FileStore
from service_kit.db import create_engine_and_sessions

from app.modules.interview_management.models import Document, Question
from app.modules.staff_learning import models as staff_models  # noqa: F401  (registers the tables)
from app.modules.staff_learning.repository import Repository
from tests.interview_management.conftest import world  # noqa: F401  (fixture)
from tests.interview_management.test_portal import SECRET
from tests.test_staff_auth import admin, get, sign_in, staff, web  # noqa: F401  (fixtures and helpers)

CORRECT, PASSAGE, QUOTE = "CORRECT-OPTION-SENTINEL", "PASSAGE-SENTINEL-TEXT", "QUOTE-SENTINEL-TEXT"
LEAKS = (CORRECT, PASSAGE, QUOTE)
PDF = b"%PDF-1.4 study guide"


def prepare(admin, title="Python developer", count=3, opened=True, source="guide.pdf"):
    """A requirement with approved questions (correct option 2) and its test settings; open unless told not to."""
    rid = admin.requirement(title)

    async def action(s):
        await s.repository.add(*[Question(
            requirement_id=rid, line="Python", text=f"Question {n}?", key=str(n), marks=1, status="approved",
            options=["WRONG-A", "WRONG-B", CORRECT, "WRONG-D"], correct=2, quote=QUOTE, passage=PASSAGE,
            document_name=source) for n in range(count)])
        await s.setups.save("admin", rid, {"question_count": str(count), "minutes": "20", "pass_rating": "6"})
        if opened:
            await s.setups.open("admin", rid)

    admin(action)
    return rid


def document(admin, world, rid, name="guide.pdf", linked=True, visible=True):  # noqa: F811
    async def add(s):
        row = Document(filename=name, sha256=name.ljust(64, "x"), size=len(PDF))
        await s.repository.add(row)
        if linked:
            await s.links.set_for_requirement("admin", rid, [row.id], [row.id])
        return row.id

    doc_id = admin(add)
    FileStore(world.settings.interview_files_path).save(doc_id, PDF)
    if visible:
        show(world, [doc_id])
    return doc_id


def show(world, ids):  # noqa: F811
    async def main():
        engine, sessions = create_engine_and_sessions(world.settings.database_url.get_secret_value())
        try:
            await Repository(sessions).replace_visible(ids)
        finally:
            await engine.dispose()

    asyncio.run(main())


def post(web, path, **data):  # noqa: F811
    data["_csrf_token"] = web.cookies.get("app_csrftoken")
    return web.post(path, data=data, follow_redirects=False)


def begin(web, rid):  # noqa: F811
    """Start a test and return the attempt's address."""
    reply = post(web, f"/staff/tests/{rid}/start")
    assert reply.status_code == 303 and reply.headers["location"].startswith("/staff/attempts/")
    return reply.headers["location"]


def choices(page):
    """Each question's ID with the position of its right option on this page (the options are shuffled)."""
    found = []
    for block in page.split("<fieldset")[1:]:
        options = re.findall(r"<span>([^<]*)</span></label>", block)
        found.append((re.search(r'name="q_([^"]+)"', block).group(1), options.index(CORRECT)))
    return found


def question_ids(page):
    return [question for question, _ in choices(page)]


def finish(web, address):  # noqa: F811
    """Answer the first question wrongly, the second rightly, leave the third; returns the attempt address."""
    page = web.get(address).text
    (first, right_first), (second, right_second) = choices(page)[:2]
    submit = re.search(r'action="([^"]+/submit)"', page).group(1)
    post(web, submit, **{f"q_{first}": str((right_first + 1) % 4), f"q_{second}": str(right_second)})
    return address


def test_a_staff_menu_replaces_the_admin_menu_on_the_staff_dashboard(admin, web):  # noqa: F811
    staff(admin)
    sign_in(web, "sam", SECRET)
    reply = get(web, "/staff")
    assert reply.status_code == 200
    for entry in ("/staff", "/staff/tests", "/staff/results"):
        assert f'href="{entry}"' in reply.text
    for label in ("Dashboard", "Tests", "My results"):
        assert label in reply.text
    for entry in ("/connections", "/people", "/requirements", "/audit", "/settings", "/interview/results",
                  "/interview/documents", "/interview/participants"):
        assert f'href="{entry}"' not in reply.text


def test_every_staff_route_needs_a_staff_sign_in(admin, web):  # noqa: F811
    for path in ("/staff", "/staff/tests", "/staff/results", "/staff/materials"):
        assert get(web, path).status_code == 303 and get(web, path).headers["location"].startswith("/login")


def test_the_dashboard_has_tiles_and_a_card_only_for_attempted_requirements(admin, web):  # noqa: F811
    staff(admin)
    first, other = prepare(admin, "Python developer"), prepare(admin, "Data analyst")
    sign_in(web, "sam", SECRET)
    empty = web.get("/staff").text
    assert "Tests taken" in empty and "ui-progress-card" not in empty
    finish(web, begin(web, first))
    page = web.get("/staff").text
    assert page.count('class="ui-progress-card"') == 1 and "Python developer" in page and "Data analyst" not in page
    assert "Tests taken" in page and "Average rating" in page and "Best rating" in page and "Tests passed" in page
    assert other not in page


def test_the_tests_page_lists_assigned_first_with_attempts_and_best(admin, web):  # noqa: F811
    person = staff(admin)
    prepare(admin, "Python developer")
    second = prepare(admin, "Data analyst")
    prepare(admin, "Closed test", opened=False)
    admin(lambda s: s.assignments.set_for_requirement("admin", second, [person.id], [person.id]))
    sign_in(web, "sam", SECRET)
    page = web.get("/staff/tests").text
    assert "Closed test" not in page
    assert page.index("Data analyst") < page.index("Python developer")
    assert page.count("Assigned") == 1
    finish(web, begin(web, second))
    again = web.get("/staff/tests").text
    row = re.search(r"<tr>(?:(?!</tr>).)*Data analyst.*?</tr>", again, re.S).group(0)
    assert "<th scope=\"col\">Requirement</th>" in again and "<th scope=\"col\">Test</th>" not in again
    assert "3 questions" in unescape(row) and "20 min" in row and "3.3" in row
    assert f'action="/staff/tests/{second}/start"' in again and 'name="_csrf_token"' in again


def test_start_twice_after_submit_gives_numbers_1_and_2_and_results_lists_both(admin, web):  # noqa: F811
    staff(admin)
    rid = prepare(admin)
    sign_in(web, "sam", SECRET)
    one = finish(web, begin(web, rid))
    two = finish(web, begin(web, rid))
    assert one != two
    page = web.get("/staff/results").text
    assert page.count('/result"') == 2 and f'href="{one}/result"' in page and f'href="{two}/result"' in page
    assert page.index(two) < page.index(one)  # newest first
    assert "Python developer" in page


def test_starting_a_running_attempt_again_resumes_it(admin, web):  # noqa: F811
    staff(admin)
    rid = prepare(admin)
    sign_in(web, "sam", SECRET)
    assert begin(web, rid) == begin(web, rid)


def test_starting_a_closed_test_says_it_is_not_open(admin, web):  # noqa: F811
    staff(admin)
    rid = prepare(admin, opened=False)
    sign_in(web, "sam", SECRET)
    reply = post(web, f"/staff/tests/{rid}/start")
    assert reply.status_code == 200 and "This test is not open right now." in reply.text


def test_the_quiz_page_and_the_open_result_redirect_hide_the_answers(admin, web):  # noqa: F811
    staff(admin)
    rid = prepare(admin)
    sign_in(web, "sam", SECRET)
    address = begin(web, rid)
    quiz = web.get(address)
    assert quiz.status_code == 200 and "Question 0?" in quiz.text and "WRONG-A" in quiz.text
    assert 'role="timer"' in quiz.text and f'action="{address}/submit"' in quiz.text
    redirect = get(web, f"{address}/result")
    assert redirect.status_code == 303 and redirect.headers["location"] == address
    assert PASSAGE not in quiz.text and QUOTE not in quiz.text  # the options are all shown, none marked
    assert not any(secret in redirect.text for secret in LEAKS)
    assert "ui-answer" not in quiz.text and "Correct" not in quiz.text


def test_a_closed_attempt_shows_marks_and_the_review_with_its_source(admin, web):  # noqa: F811
    staff(admin)
    rid = prepare(admin)
    sign_in(web, "sam", SECRET)
    address = finish(web, begin(web, rid))
    assert get(web, address).headers["location"] == f"{address}/result"
    page = unescape(web.get(f"{address}/result").text)
    assert "1 of 3" in page and "3.3 / 10" in page and "Not passed" in page
    assert CORRECT in page and PASSAGE in page and QUOTE in page and "guide.pdf" in page
    assert "Chosen" in page and "Not answered" in page


def test_an_old_attempt_without_a_source_says_so(admin, web):  # noqa: F811
    staff(admin)
    rid = prepare(admin, source="")
    sign_in(web, "sam", SECRET)
    page = web.get(f"{finish(web, begin(web, rid))}/result").text
    assert "Source not recorded" in page and CORRECT in page


def test_another_persons_attempt_is_a_404_everywhere_and_leaks_nothing(admin, web):  # noqa: F811
    staff(admin, "sam"), staff(admin, "ben")
    rid = prepare(admin)
    sign_in(web, "sam", SECRET)
    open_one = begin(web, rid)
    questions = question_ids(web.get(open_one).text)
    closed = finish(web, open_one)  # sam's first attempt is now closed
    open_two = begin(web, rid)
    post(web, "/logout")
    sign_in(web, "ben", SECRET)
    for address in (closed, open_two):
        for reply in (get(web, address), get(web, f"{address}/result"),
                      post(web, f"{address}/answer", question=questions[0], option="1"),
                      post(web, f"{address}/submit")):
            assert reply.status_code == 404, (address, reply.request.url)
            assert not any(secret in reply.text for secret in LEAKS)


def test_saving_an_answer_keeps_it_for_the_review(admin, web):  # noqa: F811
    staff(admin)
    rid = prepare(admin)
    sign_in(web, "sam", SECRET)
    address = begin(web, rid)
    question, right = choices(web.get(address).text)[0]
    assert post(web, f"{address}/answer", question=question, option=str(right)).status_code == 204
    assert post(web, f"{address}/answer", question=question, option="9").status_code == 409
    assert f'value="{right}" checked' in web.get(address).text
    post(web, f"{address}/submit")
    assert "1 of 3" in web.get(f"{address}/result").text


def test_materials_download_only_visible_linked_documents(admin, web, world):  # noqa: F811
    staff(admin)
    rid = prepare(admin)
    shown = document(admin, world, rid, "shown.pdf")
    hidden = document(admin, world, rid, "hidden.pdf", visible=False)
    unlinked = document(admin, world, rid, "loose.pdf", linked=False, visible=False)
    show(world, [shown, unlinked])  # loose.pdf is marked visible but linked to no requirement
    sign_in(web, "sam", SECRET)
    page = web.get("/staff/materials").text
    assert "shown.pdf" in page and f'href="/staff/materials/{shown}"' in page
    assert "hidden.pdf" not in page and "loose.pdf" not in page
    reply = web.get(f"/staff/materials/{shown}")
    assert reply.status_code == 200 and reply.headers["content-type"] == "application/pdf" and reply.content == PDF
    for missing in (hidden, unlinked, "0" * 32):
        assert web.get(f"/staff/materials/{missing}").status_code == 404
    show(world, [])
    assert web.get(f"/staff/materials/{shown}").status_code == 404


def test_materials_page_says_when_nothing_is_visible(admin, web):  # noqa: F811
    staff(admin)
    sign_in(web, "sam", SECRET)
    assert "No study materials are available yet." in web.get("/staff/materials").text


def test_the_quiz_countdown_syncs_with_the_server_for_its_owner_only(admin, web):  # noqa: F811
    staff(admin, "sam"), staff(admin, "ben")
    rid = prepare(admin)
    sign_in(web, "sam", SECRET)
    address = begin(web, rid)
    assert f"{address}/time" in web.get(address).text
    reply = web.get(f"{address}/time")
    assert reply.status_code == 200 and 0 < reply.json()["seconds"] <= 20 * 60
    post(web, "/logout")
    sign_in(web, "ben", SECRET)
    assert web.get(f"{address}/time").status_code == 404
    assert web.get(f"/staff/attempts/{'0' * 32}/time").status_code == 404


def test_the_shelves_are_one_per_requirement_with_visible_documents(admin, web, world):  # noqa: F811
    staff(admin)
    first, second = prepare(admin, "Python developer"), prepare(admin, "Data analyst")
    prepare(admin, "No documents")
    document(admin, world, first, "py.pdf")
    document(admin, world, second, "data.pdf", visible=False)
    sign_in(web, "sam", SECRET)
    page = web.get("/staff/materials").text
    assert page.count("<table") == 1 and "Python developer" in page and "py.pdf" in page
    assert "Data analyst" not in page and "No documents" not in page
