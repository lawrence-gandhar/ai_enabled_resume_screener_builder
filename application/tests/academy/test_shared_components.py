"""Every Academy template is built from the shared components: no hand-written markup is left."""

import re
from pathlib import Path

import app.modules.academy as academy
from tests.academy.test_courses_web import sam  # noqa: F401  (fixture)
from tests.academy.test_learning_web import clean
from tests.academy.test_ratings_web import rate, with_resource
from tests.academy.test_resources_web import switch
from tests.interview_management.conftest import world  # noqa: F401  (fixture)
from tests.test_staff_auth import admin, get, web  # noqa: F401  (fixtures and helpers)

TEMPLATES = Path(academy.__file__).parent / "templates"
FORBIDDEN = ["<table", "style=", "onsubmit=", "onclick=", "badge text-bg", "post_button", "comment_list",
             "progress_bar", "white-space", "ui-table__actions", "badge bg-"]


def test_no_academy_template_keeps_hand_written_markup():
    offenders = []
    for path in sorted(TEMPLATES.glob("*.html")):
        text = path.read_text()
        offenders += [f"{path.name}: {word}" for word in FORBIDDEN if word in text]
        offenders += [f"{path.name}: {m}" for m in re.findall(r'\son[a-z]+="', text)]
    assert offenders == []


def test_the_resource_edit_page_shows_ratings_in_the_shared_table(sam):  # noqa: F811
    cid, rid = with_resource(sam)
    rate(sam, cid, 4, "<b>nice</b>", f"/academy/courses/{cid}/resources/{rid}/rate")
    switch(sam, "sam")
    page = get(sam, f"/academy/resources/{rid}/edit").text
    clean(page)
    assert 'class="ui-table"' in page and "&lt;b&gt;nice&lt;/b&gt;" in page and "4 of 5" in page
    empty = get(sam, "/academy/resources").text
    clean(empty)
