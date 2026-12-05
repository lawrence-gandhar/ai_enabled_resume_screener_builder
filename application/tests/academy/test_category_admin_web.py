"""The Admin's Category Management page, through the real application."""

import re

from tests.academy.test_admin_web import as_admin
from tests.interview_management.conftest import world  # noqa: F401  (fixture)
from tests.academy.test_courses_web import sam  # noqa: F401  (fixture)
from tests.academy.test_resources_web import post
from tests.test_staff_auth import admin, get, web  # noqa: F401  (fixtures and helpers)

PAGE = "/academy/admin/categories"


def ids(page):
    return re.findall(rf"{PAGE}/([^/\"]+)/rename", page)


def names(page):
    return re.findall(r'<td class="[^"]*category-name[^"]*">([^<]*)</td>', page)


def add(web, name, parent_id=""):
    return post(web, PAGE, {"name": name, "parent_id": parent_id})


def test_the_page_lists_categories_with_counts_and_nesting(sam):
    as_admin(sam)
    assert "Add category" in get(sam, PAGE).text and "Top level" in get(sam, PAGE).text
    reply = add(sam, "Tech")
    assert reply.status_code == 303 and reply.headers["location"].startswith(f"{PAGE}?notice=")
    parent = ids(get(sam, PAGE).text)[1]
    assert add(sam, "Python", parent).status_code == 303
    page = get(sam, PAGE).text
    assert names(page) == ["General", "Tech", "Python"] and "ps-4" in page and "Active" in page


def test_a_duplicate_is_refused_with_its_message_and_adds_nothing(sam):
    as_admin(sam)
    add(sam, "Tech")
    reply = add(sam, "tech")
    assert reply.status_code == 200 and "A category with this name already exists here." in reply.text
    assert names(get(sam, PAGE).text) == ["General", "Tech"]


def test_rename_move_and_toggle_redirect_and_change_things(sam):
    as_admin(sam)
    add(sam, "One")
    add(sam, "Two")
    first, second = ids(get(sam, PAGE).text)[1:]
    assert post(sam, f"{PAGE}/{first}/rename", {"name": "Uno"}).status_code == 303
    assert post(sam, f"{PAGE}/{first}/move", {"direction": "down"}).status_code == 303
    assert names(get(sam, PAGE).text) == ["General", "Two", "Uno"]
    reply = post(sam, f"{PAGE}/{second}/active", {"active": "0"})
    assert reply.status_code == 303 and "notice=" in reply.headers["location"]
    assert "Inactive" in get(sam, PAGE).text
    assert "A category with this name already exists here." in post(
        sam, f"{PAGE}/{first}/rename", {"name": "two"}).text


def test_a_child_of_an_inactive_parent_says_so(sam):
    as_admin(sam)
    add(sam, "Tech")
    parent = ids(get(sam, PAGE).text)[1]
    add(sam, "Python", parent)
    post(sam, f"{PAGE}/{parent}/active", {"active": "0"})
    assert "Inactive (parent)" in get(sam, PAGE).text


def test_unknown_ids_and_bad_values_are_404(sam):
    as_admin(sam)
    add(sam, "One")
    one = ids(get(sam, PAGE).text)[1]
    assert post(sam, f"{PAGE}/nope/rename", {"name": "x"}).status_code == 404
    assert post(sam, f"{PAGE}/nope/move", {"direction": "up"}).status_code == 404
    assert post(sam, f"{PAGE}/nope/active", {"active": "1"}).status_code == 404
    assert post(sam, f"{PAGE}/{one}/move", {"direction": "sideways"}).status_code == 404
    assert post(sam, f"{PAGE}/{one}/active", {"active": "maybe"}).status_code == 404


def test_staff_get_403_on_the_page_and_every_post(sam):
    for path, data in ((PAGE, {"name": "x"}), (f"{PAGE}/x/rename", {"name": "x"}),
                       (f"{PAGE}/x/move", {"direction": "up"}), (f"{PAGE}/x/active", {"active": "1"})):
        assert post(sam, path, data).status_code == 403
    assert get(sam, PAGE).status_code == 403


def test_names_are_escaped(sam):
    as_admin(sam)
    add(sam, "<script>alert(1)</script>")
    page = get(sam, PAGE).text
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page
