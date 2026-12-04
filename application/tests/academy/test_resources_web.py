"""The Academy's Resources pages, through the real application."""

import re

import pytest

from tests.academy.test_resources import PDF
from tests.interview_management.conftest import world  # noqa: F401  (fixture)
from tests.interview_management.test_portal import SECRET
from tests.test_staff_auth import ADMIN_PASSWORD, admin, get, sign_in, staff, web  # noqa: F401  (fixtures and helpers)

BASE = "/academy/resources"


def post(web, path, data=None, files=None):
    return web.post(path, data=data or {}, files=files, headers={"x-csrftoken": web.cookies.get("app_csrftoken")},
                    follow_redirects=False)


def add_file(web, title="Notes", description="", name="n.pdf", data=PDF):
    return post(web, f"{BASE}/file", {"title": title, "description": description},
                [("file", (name, data, "application/pdf"))])


def add_link(web, title="Docs", url="https://example.org/a", description=""):
    return post(web, f"{BASE}/link", {"title": title, "description": description, "url": url})


def switch(web, username):
    web.cookies.clear()
    sign_in(web, username, SECRET)


def only_id(page):
    return re.search(rf'{BASE}/([0-9a-f]+)/edit', page).group(1)


@pytest.fixture
def sam(admin, web):  # noqa: F811
    staff(admin, "sam")
    staff(admin, "kim")
    sign_in(web, "sam", SECRET)
    return web


def test_a_staff_member_adds_a_pdf_and_downloads_it(sam):
    reply = add_file(sam, "Handbook")
    assert reply.status_code == 303 and reply.headers["location"] == f"{BASE}?notice=added"
    page = get(sam, BASE).text
    assert "Handbook" in page
    download = get(sam, f"{BASE}/{only_id(page)}/download")
    assert download.status_code == 200 and download.headers["content-type"] == "application/pdf"
    assert "attachment" in download.headers["content-disposition"] and download.content == PDF
    assert "Resource added." in get(sam, f"{BASE}?notice=added").text


def test_a_staff_member_adds_a_link_that_opens_in_a_new_tab_safely(sam):
    assert add_link(sam).status_code == 303
    page = get(sam, BASE).text
    assert re.search(r'<a [^>]*href="https://example.org/a"[^>]*>', page)
    tag = re.search(r'<a [^>]*href="https://example.org/a"[^>]*>', page).group(0)
    assert 'target="_blank"' in tag and 'rel="noopener noreferrer"' in tag


def test_refused_uploads_and_links_show_a_message_and_store_nothing(sam):
    cases = [
        (add_file(sam, name="x.pdf", data=b"hello"), "PDF"),
        (add_file(sam, title="  "), "Give the resource a title."),
        (add_link(sam, url="javascript:alert(1)"), "Enter a link starting with http"),
        (add_link(sam, title=""), "Give the resource a title."),
        (post(sam, f"{BASE}/file", {"title": "T", "description": ""}), "Choose a PDF file."),
    ]
    for reply, text in cases:
        assert reply.status_code == 200 and text in reply.text
    assert "You have not added any resource yet." in get(sam, BASE).text


def test_private_resources_are_404_for_other_staff_and_shared_ones_are_readable(sam):
    add_file(sam, "Secret")
    rid = only_id(get(sam, BASE).text)
    switch(sam, "kim")
    data = {"title": "Hacked", "description": "", "url": "", "shared": "1"}
    assert get(sam, f"{BASE}/{rid}/edit").status_code == 404
    assert post(sam, f"{BASE}/{rid}", data).status_code == 404
    assert post(sam, f"{BASE}/{rid}/delete").status_code == 404
    assert get(sam, f"{BASE}/{rid}/download").status_code == 404
    assert "Secret" not in get(sam, BASE).text
    switch(sam, "sam")
    assert post(sam, f"{BASE}/{rid}", {"title": "Secret", "description": "", "shared": "1"}).status_code == 303
    switch(sam, "kim")
    page = get(sam, BASE).text
    assert "Secret" in page and "Sam" in page and "Shared by others" in page
    assert get(sam, f"{BASE}/{rid}/download").content == PDF
    assert get(sam, f"{BASE}/{rid}/edit").status_code == 404
    assert post(sam, f"{BASE}/{rid}/delete").status_code == 404
    switch(sam, "sam")
    post(sam, f"{BASE}/{rid}", {"title": "Secret", "description": ""})
    switch(sam, "kim")
    assert get(sam, f"{BASE}/{rid}/download").status_code == 404


def test_the_owner_edits_and_deletes(sam):
    add_link(sam, "Old")
    rid = only_id(get(sam, BASE).text)
    assert "Old" in get(sam, f"{BASE}/{rid}/edit").text
    reply = post(sam, f"{BASE}/{rid}", {"title": "New", "description": "About it", "url": "https://x.org/b",
                                         "shared": "1"})
    assert reply.status_code == 303 and reply.headers["location"] == f"{BASE}?notice=updated"
    page = get(sam, BASE).text
    assert "New" in page and "About it" in page and "https://x.org/b" in page
    bad = post(sam, f"{BASE}/{rid}", {"title": "", "description": "", "url": "https://x.org/b"})
    assert bad.status_code == 200 and "Give the resource a title." in bad.text
    add_file(sam, "Gone")
    gone = [m for m in re.findall(rf"{BASE}/([0-9a-f]+)/edit", get(sam, BASE).text) if m != rid][0]
    reply = post(sam, f"{BASE}/{gone}/delete")
    assert reply.status_code == 303 and reply.headers["location"] == f"{BASE}?notice=deleted"
    assert "Gone" not in get(sam, BASE).text
    assert get(sam, f"{BASE}/{gone}/download").status_code == 404


def test_escaping(sam):
    add_link(sam, title="<script>x</script>", description="<b>bold</b>")
    page = get(sam, BASE).text
    assert "&lt;script&gt;" in page and "<script>x</script>" not in page and "<b>bold</b>" not in page


@pytest.mark.parametrize("path", [BASE, f"{BASE}/x/edit", f"{BASE}/x/download"])
def test_academy_routes_need_a_sign_in(admin, web, path):  # noqa: F811
    reply = get(web, path)
    assert reply.status_code == 303 and reply.headers["location"].startswith("/login")


def test_academy_posts_need_a_sign_in(admin, web):  # noqa: F811
    web.get("/login")
    for path in (f"{BASE}/file", f"{BASE}/link", f"{BASE}/x", f"{BASE}/x/delete"):
        assert post(web, path).status_code in (303, 401, 403)
        assert post(web, path).status_code != 200


def test_the_admin_sees_an_empty_resources_page_and_404_on_ids(admin, web):  # noqa: F811
    sign_in(web, "admin", ADMIN_PASSWORD)
    reply = get(web, BASE)
    assert reply.status_code == 200
    assert get(web, f"{BASE}/x/download").status_code == 404
    assert get(web, f"{BASE}/x/edit").status_code == 404


def test_resource_actions_appear_in_the_audit_log_with_labels(admin, web):  # noqa: F811
    staff(admin, "sam")
    sign_in(web, "sam", SECRET)
    add_link(sam := web, "Docs")
    rid = only_id(get(sam, BASE).text)
    post(sam, f"{BASE}/{rid}", {"title": "Docs", "description": "", "url": "https://x.org"})
    post(sam, f"{BASE}/{rid}/delete")
    web.cookies.clear()
    sign_in(web, "admin", ADMIN_PASSWORD)
    page = get(web, "/audit").text
    for label in ("Added resource", "Changed resource", "Deleted resource"):
        assert label in page
    assert "Sam" in page
