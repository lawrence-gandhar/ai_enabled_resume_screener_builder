"""The Academy menu and its empty pages, through the real application (phase 1)."""

import pytest

from tests.interview_management.test_portal import SECRET
from tests.test_staff_auth import ADMIN_PASSWORD, admin, get, sign_in, staff, web  # noqa: F401  (fixtures and helpers)
from tests.interview_management.conftest import world  # noqa: F401  (fixture)

PAGES = {
    "/academy": "You have not enrolled in any course yet.",
    "/academy/catalog": "No courses are published yet.",
    "/academy/created": "You have not created any course yet.",
    "/academy/resources": "You have not added any resource yet.",
}


def opening(page):
    """The attributes of the Academy dropdown's opening tag."""
    return page.split("<details", 1)[1].split(">", 1)[0]


def test_the_staff_menu_shows_the_academy_dropdown_instead_of_study_materials(admin, web):  # noqa: F811
    staff(admin)
    sign_in(web, "sam", SECRET)
    page = get(web, "/staff").text
    assert page.count("<details") == 1 and "Academy" in page
    for address in PAGES:
        assert f'href="{address}"' in page
    assert 'href="/staff/materials"' not in page and "Study materials" not in page
    for label in ("Dashboard", "Tests", "My results"):
        assert label in page
    assert "open" not in opening(page)


@pytest.mark.parametrize("address", list(PAGES))
def test_each_academy_page_shows_its_empty_state_and_keeps_the_menu_open(admin, web, address):  # noqa: F811
    staff(admin)
    sign_in(web, "sam", SECRET)
    reply = get(web, address)
    assert reply.status_code == 200 and PAGES[address] in reply.text
    assert "open" in opening(reply.text)
    current = reply.text.split('aria-current="page"')[0].rsplit('href="', 1)[1]
    assert current.startswith(address + '"')
    assert reply.text.count('aria-current="page"') == 1


def test_resources_links_to_the_admin_study_materials_which_still_work(admin, web):  # noqa: F811
    staff(admin)
    sign_in(web, "sam", SECRET)
    assert 'href="/staff/materials"' in get(web, "/academy/resources").text
    materials = get(web, "/staff/materials")
    assert materials.status_code == 200 and "open" in opening(materials.text)
    current = materials.text.split('aria-current="page"')[0].rsplit('href="', 1)[1]
    assert current.startswith("/academy/resources")


@pytest.mark.parametrize("address", list(PAGES))
def test_academy_needs_a_sign_in(admin, web, address):  # noqa: F811
    reply = get(web, address)
    assert reply.status_code == 303 and reply.headers["location"].startswith("/login")


def test_the_admin_menu_has_the_academy_management_dropdown_but_not_the_staff_pages(admin, web):  # noqa: F811
    sign_in(web, "admin", ADMIN_PASSWORD)
    page = get(web, "/").text
    assert page.count("<details") == 1 and "Academy Management" in page
    dropdown = page.split("<details", 1)[1].split("</details>", 1)[0]
    hrefs = ("/academy/admin/analytics", "/academy/admin/categories", "/academy/admin/courses")
    positions = [dropdown.index(f'href="{address}"') for address in hrefs]
    assert positions == sorted(positions)
    labels = [dropdown.index(label) for label in ("Analytics", "Category Management", "Course Management")]
    assert labels == sorted(labels)
    assert ">Courses<" not in dropdown and "open" not in opening(page)
    for staff_only in ("/academy/created", "/academy/catalog", "/academy/resources"):
        assert f'href="{staff_only}"' not in page
    assert 'href="/academy"' not in page
    for flat in ("Dashboard", "Audit log"):
        assert flat in page.split("</details>", 1)[0] + page.split("</details>", 1)[1]


def test_the_admin_dropdown_is_open_on_a_course_management_page(admin, web):  # noqa: F811
    sign_in(web, "admin", ADMIN_PASSWORD)
    reply = get(web, "/academy/admin/courses")
    assert reply.status_code == 200 and "open" in opening(reply.text)


def test_the_academy_menu_labels_come_in_order(admin, web):  # noqa: F811
    staff(admin)
    sign_in(web, "sam", SECRET)
    page = get(web, "/staff").text
    labels = ("My Learning", "Course Catalog", "Create Course", "Resources")
    positions = [page.index(f">{label}<") if f">{label}<" in page else page.index(label) for label in labels]
    assert positions == sorted(positions)


def test_old_menu_labels_are_gone(admin, web):  # noqa: F811
    staff(admin)
    sign_in(web, "sam", SECRET)
    page = get(web, "/staff").text
    assert "Created Courses" not in page
    assert page.replace("Course Catalog", "").count("Catalog") == 0
