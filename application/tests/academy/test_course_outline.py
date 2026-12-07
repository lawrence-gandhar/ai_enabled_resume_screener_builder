"""Topics and the course outline: ordering, ownership and how topics travel through a draft."""

import re

from tests.academy.test_admin_courses import act, create, draft_of, lesson
from tests.academy.test_courses_web import COURSES, general, lesson_ids, make
from tests.academy.test_courses_web import sam  # noqa: F401
from tests.interview_management.conftest import world  # noqa: F401  (fixture)
from tests.test_staff_auth import admin, web  # noqa: F401  (fixtures)
from tests.academy.test_resources_web import get, post, switch


def add_topic(web, cid, title):
    return post(web, f"{COURSES}/{cid}/topics", {"title": title})


def topic_ids(web, cid):
    return re.findall(rf"{COURSES}/{cid}/topics/([0-9a-f]+)/delete", get(web, f"{COURSES}/{cid}/edit").text)


def add(web, cid, title, topic=""):
    return post(web, f"{COURSES}/{cid}/lessons", {"title": title, "note": "n", "resource_id": "", "topic_id": topic})


def outline(web, cid, edit=True):
    """The titles of the outline from top to bottom."""
    page = get(web, f"{COURSES}/{cid}" + ("/edit" if edit else "")).text
    tree = page.split('id="course-outline"', 1)[1].split("</nav>", 1)[0]
    return re.findall(r"<summary><i[^>]*></i>([^<]+)</summary>|<span>([^<]+)</span>", tree) and [
        a or b for a, b in re.findall(r"<summary><i[^>]*></i>([^<]+)</summary>|<span>([^<]+)</span>", tree)][1:]


def test_lessons_sit_under_their_topics_and_move_within_and_between_them(sam):
    cid = make(sam)
    add_topic(sam, cid, "Alpha")
    add_topic(sam, cid, "Beta")
    alpha, beta = topic_ids(sam, cid)
    add(sam, cid, "A1", alpha)
    add(sam, cid, "B1", beta)
    add(sam, cid, "Loose")
    add(sam, cid, "A2", alpha)
    assert outline(sam, cid) == ["Loose", "Alpha", "A1", "A2", "Beta", "B1"]
    loose, a1, a2, b1 = lesson_ids(sam, cid)
    post(sam, f"{COURSES}/{cid}/lessons/{a2}/move", {"direction": "up"})
    post(sam, f"{COURSES}/{cid}/lessons/{a2}/move", {"direction": "up"})  # already first in its topic
    assert outline(sam, cid) == ["Loose", "Alpha", "A2", "A1", "Beta", "B1"]
    post(sam, f"{COURSES}/{cid}/lessons/{a2}", {"title": "A2", "note": "n", "resource_id": "", "topic_id": beta})
    assert outline(sam, cid) == ["Loose", "Alpha", "A1", "Beta", "B1", "A2"]
    post(sam, f"{COURSES}/{cid}/topics/{beta}/move", {"direction": "up"})
    post(sam, f"{COURSES}/{cid}/topics/{alpha}", {"title": "Renamed"})
    assert outline(sam, cid) == ["Loose", "Beta", "B1", "A2", "Renamed", "A1"]


def test_only_an_empty_topic_is_deleted_and_titles_and_topics_are_checked(sam):
    cid, other = make(sam), make(sam, "Other")
    assert "Give the topic a title." in add_topic(sam, cid, "  ").text
    add_topic(sam, cid, "Alpha")
    add_topic(sam, other, "Elsewhere")
    alpha, foreign = topic_ids(sam, cid)[0], topic_ids(sam, other)[0]
    assert "That topic is not part of this course." in add(sam, cid, "X", foreign).text
    assert post(sam, f"{COURSES}/{cid}/topics/{foreign}/delete").status_code == 404
    add(sam, cid, "A1", alpha)
    assert "lessons first." in post(sam, f"{COURSES}/{cid}/topics/{alpha}/delete").text
    post(sam, f"{COURSES}/{cid}/lessons/{lesson_ids(sam, cid)[0]}/delete")
    assert post(sam, f"{COURSES}/{cid}/topics/{alpha}/delete").status_code == 204
    assert topic_ids(sam, cid) == []


def test_somebody_else_cannot_touch_the_topics(sam):
    cid = make(sam)
    add_topic(sam, cid, "Alpha")
    alpha = topic_ids(sam, cid)[0]
    switch(sam, "kim")
    assert get(sam, f"{COURSES}/{cid}/topics/new").status_code == 404
    for path in ("topics", f"topics/{alpha}", f"topics/{alpha}/delete", f"topics/{alpha}/move"):
        assert post(sam, f"{COURSES}/{cid}/{path}", {"title": "X"}).status_code == 404, path


def test_topic_changes_on_a_published_course_wait_for_publish(sam):
    cid = create(sam)
    lesson(sam, cid, "One")
    act(sam, cid, "publish")
    draft = draft_of(sam, cid)
    add_topic(sam, draft, "Basics")
    one = lesson_ids(sam, draft)[0]
    post(sam, f"{COURSES}/{draft}/lessons/{one}",
         {"title": "One", "note": "n", "resource_id": "", "topic_id": topic_ids(sam, draft)[0]})
    switch(sam, "kim")
    assert outline(sam, cid, edit=False) == ["One"]
    sam.cookies.clear()
    from tests.academy.test_admin_web import as_admin
    as_admin(sam)
    assert act(sam, cid, "publish").status_code == 204
    switch(sam, "kim")
    assert outline(sam, cid, edit=False) == ["Basics", "One"]
    sam.cookies.clear()
    as_admin(sam)
    again = draft_of(sam, cid)
    assert outline(sam, again) == ["Basics", "One"] and topic_ids(sam, again) != topic_ids(sam, draft)
