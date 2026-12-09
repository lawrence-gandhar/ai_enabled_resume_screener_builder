"""Tidying imported sections with the model, and reading a printed contents page."""

import asyncio
import json

from ai_kit.llm.base import ModelError

from app.modules.academy.courses.pdf_import.clean import (
    Cleaned, CleanBlock, Cleaner, ContentsEntry, ContentsReply, contents_outline, same_words)
from app.modules.academy.courses.pdf_import.convert import plain_blocks
from app.modules.academy.courses.pdf_import.outline import Entry

TEXT = "Install the tool first.\n\nThen run it from a terminal window."


class Model:
    """A model that answers with what the test gives it, and counts the questions."""

    def __init__(self, *replies, error=None):
        self.replies, self.error, self.calls = list(replies), error, 0

    async def generate(self, system, user, schema):
        self.calls += 1
        if self.error:
            raise self.error
        return self.replies[min(self.calls, len(self.replies)) - 1]


def paragraphs(*texts) -> Cleaned:
    return Cleaned(blocks=[CleanBlock(type="paragraph", text=text) for text in texts])


def clean(model, text=TEXT, size=8192):
    return asyncio.run(Cleaner(model, size).clean("Title", text))


def test_clean_uses_model_blocks_when_words_match():
    blocks, cleaned = clean(Model(Cleaned(blocks=[
        CleanBlock(type="header", text="Install the tool first.", level=2),
        CleanBlock(type="paragraph", text="Then run it from a terminal window.")])))
    assert cleaned and [b["type"] for b in blocks] == ["header", "paragraph"]


def test_clean_keeps_plain_blocks_when_words_are_dropped():
    blocks, cleaned = clean(Model(paragraphs("Install the tool first.")))
    assert not cleaned and blocks == plain_blocks(TEXT)


def test_clean_keeps_plain_blocks_when_words_are_added():
    blocks, cleaned = clean(Model(paragraphs(*TEXT.split("\n\n"), "Also buy a new computer today.")))
    assert not cleaned and blocks == plain_blocks(TEXT)


def test_clean_keeps_plain_blocks_on_model_error():
    assert clean(Model(error=ModelError("model_unavailable"))) == (plain_blocks(TEXT), False)


def test_clean_without_a_model_keeps_plain_blocks():
    assert clean(None) == (plain_blocks(TEXT), False)


def test_clean_splits_long_text_into_several_calls():
    text = "\n\n".join(f"Paragraph number {n} has some words in it." for n in range(300))
    model = Model(*[paragraphs(*[f"Paragraph number {n} has some words in it."]) for n in range(300)])
    clean(model, text, size=6000)
    assert model.calls > 1


def test_clean_output_is_escaped_and_parsed():
    blocks, cleaned = clean(Model(paragraphs("Install the tool first.", "Then run <img src=x onerror=1> it from a "
                                                                          "terminal window.")), TEXT.replace(
        "run it", "run <img src=x onerror=1> it"))
    assert cleaned and "<img" not in json.dumps(blocks)


def test_same_words_ignores_case_punctuation_and_small_differences():
    assert same_words("Hello, World again " * 30, [{"type": "paragraph", "data": {"text": "hello world AGAIN " * 30}}])
    assert not same_words("one two three four five six seven eight nine ten", [{"type": "paragraph", "data": {"text": "one two"}}])


PAGES = ["Contents\nIntro 3\nSetup 4\nUsage 5", "cover", "Intro\nwords", "Setup\nwords", "Usage\nwords"]


def test_contents_outline_matches_titles_to_pages():
    model = Model(ContentsReply(entries=[ContentsEntry(title="Intro", level=1), ContentsEntry(title="Setup", level=2),
                                         ContentsEntry(title="Usage", level=1), ContentsEntry(title="Nowhere", level=1)]))
    found = asyncio.run(contents_outline(model, PAGES))
    assert found == [Entry("Intro", 1, 2), Entry("Setup", 2, 3), Entry("Usage", 1, 4)]


def test_contents_outline_without_model_or_on_error_is_empty():
    assert asyncio.run(contents_outline(None, PAGES)) == []
    assert asyncio.run(contents_outline(Model(error=ModelError("model_unavailable")), PAGES)) == []
