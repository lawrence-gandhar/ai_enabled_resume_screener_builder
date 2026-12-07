"""Lesson pages: what the editor may save, who sees pictures, and how old lessons become pages."""

import importlib.util
import json
from pathlib import Path

import pytest
from ai_kit.errors import Rejected

from app.modules.academy.courses import content
from tests.academy.test_courses_web import COURSES, lesson_ids, lesson_page, make, sam  # noqa: F401
from tests.academy.test_resources_web import get, post, switch
from tests.interview_management.conftest import world  # noqa: F401  (fixture)
from tests.test_staff_auth import admin, web  # noqa: F401  (fixtures)

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


def page(*blocks):
    return json.dumps({"blocks": [{"type": kind, "data": data} for kind, data in blocks]})


def test_every_kind_of_block_is_kept_and_empty_ones_are_dropped():
    blocks = content.parse(page(
        ("header", {"text": "H", "level": 9}), ("paragraph", {"text": "  "}), ("info", {"text": "i"}),
        ("warning", {"text": "w"}), ("success", {"text": "s"}), ("error", {"text": "e"}),
        ("list", {"style": "ordered", "items": [{"content": "one", "items": [{"content": "two"}]}]}),
        ("code", {"code": "<x>"}), ("resource", {"resource_id": ""}), ("expand", {"title": "", "text": "more"})))
    assert [b["type"] for b in blocks] == ["header", "info", "warning", "success", "error", "list", "code", "expand"]
    assert blocks[0]["data"]["level"] == 2 and blocks[-1]["data"]["title"] == "More"
    assert content.parse("") == [] and content.dumps([]) == ""


def test_scripts_and_unsafe_links_are_stripped_from_text():
    dirty = '<b>ok</b><script>x()</script><img src=x onerror=y()><a href="javascript:z()" onclick="q()">l</a>'
    text = content.parse(page(("paragraph", {"text": dirty})))[0]["data"]["text"]
    assert "<b>ok</b>" in text
    for bad in ("script", "onerror", "onclick", "javascript", "<img"):
        assert bad not in text


@pytest.mark.parametrize("raw", [
    "not json", "[]", '{"blocks": 1}', page(("raw", {"html": "<b>"})), page(("paragraph", {"text": 5})),
    page(("image", {"file": {"url": "https://example.org/a.png"}})),
    page(("image", {"file": {"url": "/academy/images/../secret"}})), page(("resource", {"resource_id": "nope"}))])
def test_anything_else_is_refused(raw):
    with pytest.raises(Rejected):
        content.parse(raw)


def upload(web, cid, data=PNG):
    return web.post(f"{COURSES}/{cid}/images", files={"image": ("a.png", data, "image/png")},
                    headers={"x-csrftoken": web.cookies.get("app_csrftoken")})


def save(web, cid, lid, raw):
    return post(web, f"{COURSES}/{cid}/lessons/{lid}/content", {"content": raw})


def test_the_author_saves_a_page_and_readers_see_it_rendered(sam):
    cid = make(sam)
    post(sam, f"{COURSES}/{cid}/lessons", {"title": "Blank"})
    lid = lesson_ids(sam, cid)[0]
    edit = get(sam, f"{COURSES}/{cid}/edit?lesson={lid}")
    policy = edit.headers["content-security-policy"]
    nonce = policy.split("'nonce-")[1].split("'")[0]
    assert f'nonce="{nonce}"' in edit.text and "default-src 'self'" in policy and "ui-block-editor" in edit.text
    assert "nonce" not in get(sam, f"{COURSES}/{cid}").headers["content-security-policy"]
    assert save(sam, cid, lid, page(("info", {"text": "Keep overlap"}), ("code", {"code": "<x>"}))).status_code == 200
    shown = lesson_page(sam, cid)
    assert "ui-blocks__callout--info" in shown and "Keep overlap" in shown and "&lt;x&gt;" in shown
    bad = save(sam, cid, lid, "nonsense")
    assert bad.status_code == 422 and "not allowed" in bad.json()["error"]
    switch(sam, "kim")
    assert save(sam, cid, lid, page()).status_code == 404


def test_pictures_are_checked_and_shown_only_to_those_who_may_open_the_course(sam):
    cid, other = make(sam), make(sam, "Other")
    assert upload(sam, cid, b"<svg/>").json()["success"] == 0
    url = upload(sam, cid).json()["file"]["url"]
    found = get(sam, url)
    assert found.status_code == 200 and found.headers["content-type"] == "image/png" and found.content == PNG
    post(sam, f"{COURSES}/{other}/lessons", {"title": "L"})
    picture = page(("image", {"file": {"url": url}, "caption": "c"}))
    assert save(sam, other, lesson_ids(sam, other)[0], picture).status_code == 422  # another course's picture
    switch(sam, "kim")
    assert get(sam, url).status_code == 404
    assert upload(sam, cid).status_code == 404


def test_old_notes_and_resources_become_blocks():
    path = Path(__file__).parents[2] / "migrations/versions/0029_academy_lesson_pages.py"
    spec = importlib.util.spec_from_file_location("migration_0029", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    made = content.parse(migration.blocks("one <b>\nline\n\ntwo", "a" * 32))
    assert [b["type"] for b in made] == ["paragraph", "paragraph", "resource"]
    assert made[0]["data"]["text"] == "one &lt;b&gt;<br>line"
    assert migration.blocks("", "") == ""
