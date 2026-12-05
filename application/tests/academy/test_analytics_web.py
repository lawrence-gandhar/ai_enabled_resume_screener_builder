"""The Admin's Analytics page and its average-review-time formatting, through the real application."""

from datetime import timedelta

import pytest

from app.modules.academy.presenters.analytics import review_time
from tests.academy.test_admin_web import as_admin
from tests.academy.test_courses_web import add_category, make, sam  # noqa: F401  (fixture)
from tests.academy.test_learning_web import enrolled
from tests.academy.test_resources_web import post
from tests.interview_management.conftest import world  # noqa: F401  (fixture)
from tests.test_staff_auth import admin, get, web  # noqa: F401  (fixtures and helpers)

PAGE = "/academy/admin/analytics"


@pytest.mark.parametrize("taken, text", [
    (None, "No reviews yet"),
    (timedelta(0), "0 min"),
    (timedelta(minutes=45), "45 min"),
    (timedelta(hours=1), "1 h"),
    (timedelta(hours=3, minutes=20), "3 h 20 min"),
    (timedelta(hours=23, minutes=59), "23 h 59 min"),
    (timedelta(days=2, hours=4, minutes=30), "2 d 4 h"),
    (timedelta(days=2), "2 d"),
])
def test_average_review_time_is_worded_for_people(taken, text):
    assert review_time(taken) == text


def test_the_page_shows_tiles_bars_and_the_most_popular_course(sam):
    cid = enrolled(sam, "Python")
    make(sam, "Draft one")
    as_admin(sam)
    page = get(sam, PAGE).text
    for label in ("Courses", "In the catalog", "Waiting for review", "Learners", "Completions", "Average review time"):
        assert label in page
    assert "No reviews yet" in page
    assert "Courses by status" in page and "Courses by category" in page and "New courses per week" in page
    assert "<progress" in page and "style=\"--ui-bar" not in page and "General" in page
    top = page.split("Most popular courses", 1)[1]
    assert f'href="/academy/admin/courses/{cid}"' in top and "Python" in top
    assert 'id="top-courses-table"' in top and 'title="Open"' in top and "ui-table__action" in top


def test_an_empty_installation_renders_its_empty_texts(admin, web):  # noqa: F811
    from tests.test_staff_auth import sign_in, ADMIN_PASSWORD
    assert sign_in(web, "admin", ADMIN_PASSWORD).status_code == 303
    page = get(web, PAGE).text
    assert "No reviews yet" in page and "No courses have been created yet." in page
    assert "Most popular courses" in page and "No course has a learner yet." in page


def test_staff_cannot_open_the_page(sam):
    assert get(sam, PAGE).status_code == 403


def test_a_category_name_is_escaped(admin, sam):  # noqa: F811
    evil = add_category(admin, "<script>alert(1)</script>")
    assert post(sam, "/academy/courses", {"title": "T", "description": "", "category_id": evil}).status_code == 303
    as_admin(sam)
    page = get(sam, PAGE).text
    assert "&lt;script&gt;alert(1)" in page and "<script>alert(1)" not in page
