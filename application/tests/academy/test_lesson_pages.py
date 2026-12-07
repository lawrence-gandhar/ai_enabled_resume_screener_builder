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


MP4 = b"\x00\x00\x00\x18ftypmp42" + bytes(range(256)) * 20


@pytest.mark.parametrize("given, stored, player", [
    ("https://youtu.be/dQw4w9WgXcQ?t=3", "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
     "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"),
    ("https://www.youtube.com/shorts/dQw4w9WgXcQ", "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
     "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"),
    ("https://vimeo.com/123456", "https://vimeo.com/123456", "https://player.vimeo.com/video/123456"),
    ("https://player.vimeo.com/video/123456?h=ab12", "https://vimeo.com/123456/ab12",
     "https://player.vimeo.com/video/123456?h=ab12")])
def test_a_youtube_or_vimeo_link_is_kept_in_one_form(given, stored, player):
    assert content.video_url(given) == stored and content.embed(stored) == player


@pytest.mark.parametrize("url", [
    "https://example.org/v.mp4", "https://youtube.com.evil.org/watch?v=dQw4w9WgXcQ", "javascript:alert(1)",
    "https://www.youtube.com/watch?v=short", "https://vimeo.com/abc", "/academy/videos/../x", "http://["])
def test_other_video_links_are_refused(url):
    with pytest.raises(Rejected):
        content.video_url(url)


def upload_video(web, cid, data=MP4):
    return web.post(f"{COURSES}/{cid}/videos", files={"video": ("v.mp4", data, "video/mp4")},
                    headers={"x-csrftoken": web.cookies.get("app_csrftoken")})


def test_an_uploaded_video_plays_in_parts_for_those_who_may_open_the_course(sam):
    cid = make(sam)
    assert upload_video(sam, cid, b"<html>").status_code == 422
    url = upload_video(sam, cid).json()["url"]
    whole = get(sam, url)
    assert whole.status_code == 200 and whole.content == MP4 and whole.headers["content-type"] == "video/mp4"
    assert whole.headers["accept-ranges"] == "bytes"
    for wanted, expected, span in (("bytes=10-19", MP4[10:20], f"10-19/{len(MP4)}"),
                                   ("bytes=-5", MP4[-5:], f"{len(MP4) - 5}-{len(MP4) - 1}/{len(MP4)}")):
        part = sam.get(url, headers={"range": wanted})
        assert part.status_code == 206 and part.content == expected and part.headers["content-range"] == f"bytes {span}"
    assert sam.get(url, headers={"range": "bytes=999999-"}).status_code == 416
    assert get(sam, url.replace("videos", "images")).status_code == 404
    switch(sam, "kim")
    assert get(sam, url).status_code == 404
    assert upload_video(sam, cid).status_code == 404


def test_video_blocks_show_a_player_and_only_lesson_pages_may_embed_one(sam):
    cid = make(sam)
    post(sam, f"{COURSES}/{cid}/lessons", {"title": "Watch"})
    lid = lesson_ids(sam, cid)[0]
    url = upload_video(sam, cid).json()["url"]
    blocks = page(("video", {"url": url}), ("video", {"url": "https://youtu.be/dQw4w9WgXcQ", "caption": "Talk"}))
    assert save(sam, cid, lid, blocks).status_code == 200
    reply = get(sam, f"{COURSES}/{cid}?lesson={lid}")
    assert f'src="{url}"' in reply.text and "youtube-nocookie.com/embed/dQw4w9WgXcQ" in reply.text
    assert "frame-src https://www.youtube-nocookie.com https://player.vimeo.com" in reply.headers["content-security-policy"]
    assert "frame-src" not in get(sam, f"{COURSES}/{cid}").headers["content-security-policy"]
    bad = save(sam, cid, lid, page(("video", {"url": "https://example.org/x"})))
    assert bad.status_code == 422 and "YouTube or Vimeo" in bad.json()["error"]
    picture = upload(sam, cid).json()["file"]["url"].replace("images", "videos")
    assert save(sam, cid, lid, page(("video", {"url": picture}))).status_code == 422  # a picture is not a video
