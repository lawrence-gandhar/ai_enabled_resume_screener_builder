"""Turning a PDF's text and pictures into lesson blocks."""

import base64
import io
import json

from PIL import Image

from app.modules.academy.courses import content
from app.modules.academy.courses.pdf_import.convert import page_images, plain_blocks, text_of
from tests.academy.pdf_fixtures import make_pdf, pages, reader_of


def kinds(blocks):
    return [block["type"] for block in blocks]


def test_wrapped_lines_join_into_one_paragraph():
    blocks = plain_blocks("This sentence runs\nover three lines\nof the page.")
    assert blocks == [{"type": "paragraph", "data": {"text": "This sentence runs over three lines of the page."}}]


def test_blank_line_splits_paragraphs():
    assert [b["data"]["text"] for b in plain_blocks("First paragraph here.\n\nSecond paragraph here.")] == [
        "First paragraph here.", "Second paragraph here."]


def test_bullets_make_an_unordered_list():
    (block,) = plain_blocks("• apples\n• pears")
    assert block["type"] == "list" and block["data"]["style"] == "unordered"
    assert [item["content"] for item in block["data"]["items"]] == ["apples", "pears"]


def test_numbers_make_an_ordered_list():
    (block,) = plain_blocks("1. first\n2) second")
    assert block["data"]["style"] == "ordered"
    assert [item["content"] for item in block["data"]["items"]] == ["first", "second"]


def test_indented_block_is_code():
    (block,) = plain_blocks("    def f():\n        return 1")
    assert block == {"type": "code", "data": {"code": "def f():\n    return 1"}}


def test_short_title_line_is_a_heading():
    blocks = plain_blocks("Getting Started\n\nInstall the tool first and then run it from a terminal.")
    assert kinds(blocks) == ["header", "paragraph"]
    assert blocks[0]["data"] == {"text": "Getting Started", "level": 3}


def test_markup_in_text_is_escaped():
    (block,) = plain_blocks("<script>x</script> & <b onclick=1>hi</b> are plain words in this text.")
    assert "<script" not in block["data"]["text"] and "&lt;script&gt;" in block["data"]["text"]


def test_every_plain_block_passes_content_parse():
    blocks = plain_blocks("Title Line\n\nBody text that goes on.\n\n• one\n• two\n\n    code()\n\n1. a\n2. b")
    assert len(content.parse(json.dumps({"blocks": blocks}))) == len(blocks)


def test_text_of_reads_a_page_range():
    reader = reader_of(make_pdf(pages("<p>alpha page</p>", "<p>beta page</p>", "<p>gamma page</p>")))
    text = text_of(reader, 1, 2)
    assert "beta" in text and "gamma" in text and "alpha" not in text


def _png(size: int) -> str:
    buffer = io.BytesIO()
    Image.effect_noise((size, size), 80).convert("RGB").save(buffer, "PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


def test_page_images_skips_small_pictures():
    small = reader_of(make_pdf(f'<p>x</p><img src="{_png(10)}">'))
    assert page_images(small, 0, 0) == []
    large = reader_of(make_pdf(f'<p>x</p><img src="{_png(200)}">'))
    ((data, kind),) = page_images(large, 0, 0)
    assert kind in ("image/png", "image/jpeg") and len(data) > 1000
