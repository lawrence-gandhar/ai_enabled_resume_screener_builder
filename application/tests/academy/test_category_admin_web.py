"""The Admin's Categories pages, through the real application."""

import re

from tests.academy.test_admin_web import as_admin
from tests.interview_management.conftest import world  # noqa: F401  (fixture)
from tests.academy.test_courses_web import sam  # noqa: F401  (fixture)
from tests.academy.test_resources_web import post as plain_post
from tests.test_staff_auth import admin, get, web  # noqa: F401  (fixtures and helpers)

PAGE = "/academy/admin/categories"
DASH = "— "


def post(web, path, data=None):
    """A form post as an htmx row action makes it (CSRF header, HX-Request)."""
    reply = plain_post(web, path, data)
    return reply


def htmx(web, path, data=None):
    return web.post(path, data=data or {}, follow_redirects=False,
                    headers={"x-csrftoken": web.cookies.get("app_csrftoken"), "hx-request": "true"})


def ids(page):
    return re.findall(rf'href="{PAGE}/([0-9a-f]+)"', page)


def names(page):
    table = page.split('id="categories-table"', 1)[1]
    return [n.replace(DASH, "- ") for n in re.findall(r"<td>([^<]*)</td>\s*<td>\s*<span", table)]


def add(web, name, parent_id=""):
    return post(web, PAGE, {"name": name, "parent_id": parent_id})


def test_the_page_uses_the_shared_table_with_icon_only_actions(sam):
    as_admin(sam)
    page = get(sam, PAGE).text
    assert "Add category" in page and 'hx-get="/academy/admin/categories/new"' in page and 'hx-target="#panel-body"' in page
    assert "Top level" not in page and 'id="categories-table"' in page  # the form is in the side panel
    assert "ui-table__action" in page and 'title="Open"' in page and 'title="Deactivate"' in page
    assert 'title="Move up"' not in page and 'title="Move down"' not in page  # General is alone
    for text in (">Rename<", ">Up<", ">Down<", ">Deactivate<", ">Activate<", "category-name", "ps-4", "<form method=\"post\" action=\"/academy/admin/categories/"):
        assert text not in page
    assert 'class="btn btn-primary ui-button"' in page and "/rename" not in page


def test_children_are_indented_by_a_prefix_and_move_buttons_show_only_when_movable(sam):
    as_admin(sam)
    assert add(sam, "Tech").status_code == 303
    parent = ids(get(sam, PAGE).text)[1]
    assert add(sam, "Python", parent).status_code == 303
    add(sam, "Rust", parent)
    page = get(sam, PAGE).text
    assert names(page) == ["General", "Tech", "- Python", "- Rust"] and "Active" in page
    assert page.count('title="Move up"') == 2 and page.count('title="Move down"') == 2
    assert 'hx-vals=\'{"direction": "up"}\'' in page and 'hx-vals=\'{"active": "0"}\'' in page
    assert f'hx-post="{PAGE}/{parent}/move"' in page and 'hx-target="#categories-table"' in page


def test_the_categories_page_is_titled_categories(sam):
    as_admin(sam)
    page = get(sam, PAGE).text
    assert 'class="ui-page-header__title">Categories</h1>' in page and "Category Management" not in page


def test_a_duplicate_is_refused_with_its_message_and_adds_nothing(sam):
    as_admin(sam)
    add(sam, "Tech")
    reply = add(sam, "tech")
    assert reply.status_code == 200 and "A category with this name already exists here." in reply.text
    assert names(get(sam, PAGE).text) == ["General", "Tech"]


def test_adding_redirects_with_a_notice(sam):
    as_admin(sam)
    reply = add(sam, "Tech")
    assert reply.status_code == 303 and reply.headers["location"] == f"{PAGE}?notice=added"
    assert "Category added." in get(sam, reply.headers["location"]).text


def test_the_add_form_is_a_side_panel_fragment_that_redirects_by_header_and_shows_field_errors(sam):
    as_admin(sam)
    panel = get(sam, f"{PAGE}/new").text
    assert "<html" not in panel and f'hx-post="{PAGE}"' in panel and 'hx-target="#panel-body"' in panel
    assert "Top level" in panel and 'name="name"' in panel and 'name="parent_id"' in panel
    bad = htmx(sam, PAGE, {"name": "  ", "parent_id": ""})
    assert bad.status_code == 200 and "<html" not in bad.text and "Enter a category name." in bad.text
    ok = htmx(sam, PAGE, {"name": "Tech", "parent_id": ""})
    assert ok.status_code == 204 and ok.headers["hx-redirect"] == f"{PAGE}?notice=added"
    assert "Tech" in get(sam, PAGE).text


def test_the_details_page_renames_and_shows_errors(sam):
    as_admin(sam)
    add(sam, "One")
    add(sam, "Two")
    first, second = ids(get(sam, PAGE).text)[1:]
    page = get(sam, f"{PAGE}/{first}").text
    assert "Details" in page and 'value="One"' in page and "Save changes" in page and "Categories" in page
    assert f'href="{PAGE}"' in page and "la-arrow-left" in page and "btn btn-light ui-button" in page
    reply = post(sam, f"{PAGE}/{first}", {"name": "Uno"})
    assert reply.status_code == 303 and reply.headers["location"] == f"{PAGE}/{first}?notice=renamed"
    assert "Category renamed." in get(sam, reply.headers["location"]).text
    refused = post(sam, f"{PAGE}/{first}", {"name": "two"})
    assert refused.status_code == 200 and "A category with this name already exists here." in refused.text
    assert 'value="two"' in refused.text and "is-invalid" in refused.text
    assert "Uno" in names(get(sam, PAGE).text)
    assert post(sam, f"{PAGE}/{second}", {"name": " "}).status_code == 200


def test_move_and_toggle_are_htmx_actions_that_redirect_back_with_a_notice(sam):
    as_admin(sam)
    add(sam, "One")
    add(sam, "Two")
    first, second = ids(get(sam, PAGE).text)[1:]
    moved = htmx(sam, f"{PAGE}/{first}/move", {"direction": "down"})
    assert moved.status_code == 204 and moved.headers["hx-redirect"] == f"{PAGE}?notice=moved"
    assert names(get(sam, PAGE).text) == ["General", "Two", "One"]
    off = htmx(sam, f"{PAGE}/{second}/active", {"active": "0"})
    assert off.status_code == 204 and off.headers["hx-redirect"] == f"{PAGE}?notice=deactivated"
    page = get(sam, PAGE).text
    assert "Inactive" in page and 'title="Activate"' in page
    assert htmx(sam, f"{PAGE}/{second}/active", {"active": "1"}).headers["hx-redirect"].endswith("activated")


def test_a_child_of_an_inactive_parent_says_so(sam):
    as_admin(sam)
    add(sam, "Tech")
    parent = ids(get(sam, PAGE).text)[1]
    add(sam, "Python", parent)
    htmx(sam, f"{PAGE}/{parent}/active", {"active": "0"})
    assert "Inactive (parent)" in get(sam, PAGE).text


def test_unknown_ids_and_bad_values_are_404(sam):
    as_admin(sam)
    add(sam, "One")
    one = ids(get(sam, PAGE).text)[1]
    assert get(sam, f"{PAGE}/nope").status_code == 404
    assert post(sam, f"{PAGE}/nope", {"name": "x"}).status_code == 404
    assert htmx(sam, f"{PAGE}/nope/move", {"direction": "up"}).status_code == 404
    assert htmx(sam, f"{PAGE}/nope/active", {"active": "1"}).status_code == 404
    assert htmx(sam, f"{PAGE}/{one}/move", {"direction": "sideways"}).status_code == 404
    assert htmx(sam, f"{PAGE}/{one}/active", {"active": "maybe"}).status_code == 404
    assert post(sam, f"{PAGE}/{one}/rename", {"name": "x"}).status_code in (404, 405)


def test_staff_get_403_on_the_pages_and_every_post(sam):
    for path, data in ((PAGE, {"name": "x"}), (f"{PAGE}/x", {"name": "x"}),
                       (f"{PAGE}/x/move", {"direction": "up"}), (f"{PAGE}/x/active", {"active": "1"})):
        assert post(sam, path, data).status_code == 403
    assert get(sam, PAGE).status_code == 403 and get(sam, f"{PAGE}/x").status_code == 403


def test_names_are_escaped(sam):
    as_admin(sam)
    add(sam, "<script>alert(1)</script>")
    other = ids(get(sam, PAGE).text)[1]
    for page in (get(sam, PAGE).text, get(sam, f"{PAGE}/{other}").text):
        assert "<script>alert(1)</script>" not in page and "&lt;script&gt;" in page
