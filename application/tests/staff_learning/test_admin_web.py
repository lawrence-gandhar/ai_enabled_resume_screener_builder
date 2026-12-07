"""The Admin's pages for study materials and staff progress, through the real application."""

import re
from html import unescape

import pytest

from tests.interview_management.conftest import world  # noqa: F401  (fixture)
from tests.interview_management.test_portal import SECRET
from tests.staff_learning.test_staff_web import begin, document, finish, post, prepare
from tests.test_staff_auth import ADMIN_PASSWORD, admin, get, sign_in, staff, web  # noqa: F401

COURSES = "This person has not enrolled in any course yet."


def as_admin(web):  # noqa: F811
    assert sign_in(web, "admin", ADMIN_PASSWORD).status_code == 303


@pytest.mark.parametrize("method,path", [
    ("get", "/learning/materials"), ("get", "/learning/staff"), ("get", "/learning/staff/x"),
    ("post", "/learning/materials")])
def test_staff_gets_403_on_every_admin_learning_route(admin, web, method, path):  # noqa: F811
    staff(admin)
    sign_in(web, "sam", SECRET)
    reply = get(web, path) if method == "get" else post(web, path, name="x")
    assert reply.status_code == 403


def test_admin_marks_a_document_visible_and_staff_sees_and_downloads_it(admin, web, world):  # noqa: F811
    staff(admin)
    rid = prepare(admin)
    shown = document(admin, world, rid, "shown.pdf", visible=False)
    other = document(admin, world, rid, "other.pdf", visible=False)
    as_admin(web)
    page = web.get("/learning/materials").text
    assert "shown.pdf" in page and "other.pdf" in page and " checked" not in page
    assert post(web, "/learning/materials", ids=[shown]).status_code in (204, 303)
    assert web.get("/learning/materials").text.count(" checked") == 1
    post(web, "/logout")
    sign_in(web, "sam", SECRET)
    staff_page = web.get("/staff/materials").text
    assert "shown.pdf" in staff_page and "other.pdf" not in staff_page
    assert web.get(f"/staff/materials/{shown}").status_code == 200
    assert web.get(f"/staff/materials/{other}").status_code == 404


def test_the_staff_list_shows_each_members_numbers(admin, web):  # noqa: F811
    staff(admin, "sam"), staff(admin, "ben")
    rid = prepare(admin)
    sign_in(web, "sam", SECRET)
    finish(web, begin(web, rid))
    finish(web, begin(web, rid))
    post(web, "/logout")
    as_admin(web)
    page = unescape(web.get("/learning/staff").text)
    for heading in ("Tests taken", "Passed", "Average", "Best", "Growth"):
        assert heading in page
    sam = re.search(r"<tr>(?:(?!</tr>).)*Sam.*?</tr>", page, re.S).group(0)
    cells = re.findall(r"<td>(.*?)</td>", sam, re.S)
    assert [c.strip() for c in cells[1:5]] == ["2", "0", "3.3", "3.3"] and "+0.0" in cells[5]
    ben = re.search(r"<tr>(?:(?!</tr>).)*Ben.*?</tr>", page, re.S).group(0)
    assert [c.strip() for c in re.findall(r"<td>(.*?)</td>", ben, re.S)[1:5]] == ["0", "0", "—", "—"]


def test_staff_detail_shows_growth_cards_attempts_and_empty_courses_section(admin, web):  # noqa: F811
    person = staff(admin)
    rid = prepare(admin, "Python developer")
    sign_in(web, "sam", SECRET)
    finish(web, begin(web, rid))
    finish(web, begin(web, rid))
    post(web, "/logout")
    as_admin(web)
    page = unescape(web.get(f"/learning/staff/{person.id}").text)
    assert "Sam" in page and "Tests taken" in page and "Average rating" in page
    assert page.count('class="ui-progress-card"') == 1 and "Python developer" in page
    assert "Data analyst" not in page
    assert "First" in page and "Latest" in page and "Change" in page and "+0.0" in page
    assert re.search(r"\d{4}-\d{2}", page) and "3.3" in page
    assert "Finished tests" in page and page.count("3 of 3") == 0 and page.count("1 of 3") == 2
    assert "Courses" in page and COURSES in page


def test_staff_detail_without_attempts_has_empty_sections(admin, web):  # noqa: F811
    person = staff(admin)
    as_admin(web)
    page = web.get(f"/learning/staff/{person.id}").text
    assert 'class="ui-progress-card"' not in page and COURSES in page


def test_unknown_or_non_staff_participant_detail_is_404(admin, web):  # noqa: F811
    candidate = admin.participant("asha")
    as_admin(web)
    assert web.get(f"/learning/staff/{candidate.id}").status_code == 404
    assert web.get("/learning/staff/" + "0" * 32).status_code == 404


def test_the_admin_menu_has_the_staff_learning_group_and_audit_labels(admin, web):  # noqa: F811
    as_admin(web)
    page = web.get("/").text
    for entry in ("/learning/materials", "/learning/staff"):
        assert f'href="{entry}"' in page
    for label in ("Study materials", "Staff progress"):
        assert label in page
    assert "/learning/domains" not in page and "Domains" not in page


def test_the_domain_addresses_are_gone(admin, web):  # noqa: F811
    as_admin(web)
    for path in ("/learning/domains", "/learning/domains/anything", "/learning/domains/req:x/tests"):
        assert get(web, path).status_code == 404
        assert post(web, path, name="x").status_code == 404
