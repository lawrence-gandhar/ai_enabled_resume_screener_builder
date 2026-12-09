"""Reading a PDF's bookmarks and planning the course's topics and lessons from them."""

import pytest
from ai_kit.errors import Rejected

from app.modules.academy.courses.pdf_import.outline import Entry, PlannedLesson, PlannedTopic, plan, read_outline
from tests.academy.pdf_fixtures import make_pdf, pages, reader_of


def test_bookmarks_become_entries():
    reader = reader_of(make_pdf(pages("<h1>Intro</h1><p>a</p>", "<h2>Setup</h2><p>b</p>", "<h1>Usage</h1><p>c</p>")))
    assert read_outline(reader) == [Entry("Intro", 1, 0), Entry("Setup", 2, 1), Entry("Usage", 1, 2)]


def test_no_bookmarks_gives_no_entries():
    assert read_outline(reader_of(make_pdf("<p>just text</p>"))) == []


class Stub:
    """A reader whose bookmarks are made by hand."""

    def __init__(self, outline, count):
        self.outline, self.pages = outline, [None] * count

    def get_destination_page_number(self, item):
        return item["page"]


def mark(title, page):
    return {"/Title": title, "page": page}


def test_blank_and_out_of_range_entries_are_dropped_or_clamped():
    stub = Stub([mark("  ", 0), mark("Late", 99), mark(" Early ", 1), mark("Negative", -3)], 5)
    assert read_outline(stub) == [Entry("Negative", 1, 0), Entry("Early", 1, 1), Entry("Late", 1, 4)]


def test_too_many_entries_are_refused():
    with pytest.raises(Rejected) as error:
        read_outline(Stub([mark(f"E{n}", 0) for n in range(601)], 1))
    assert error.value.code == "import_too_big"


def e(title, level, page):
    return Entry(title, level, page)


def test_two_top_levels_make_topics():
    found = plan([e("A", 1, 0), e("A1", 2, 1), e("A2", 2, 2), e("B", 1, 3), e("B1", 2, 4)], 6, "guide")
    assert found == [
        PlannedTopic("A", [PlannedLesson("A", 0, 0, []), PlannedLesson("A1", 1, 1, []), PlannedLesson("A2", 2, 2, [])]),
        PlannedTopic("B", [PlannedLesson("B", 3, 3, []), PlannedLesson("B1", 4, 5, [])])]


def test_top_level_without_children_becomes_topic_with_one_lesson():
    found = plan([e("A", 1, 0), e("A1", 2, 1), e("Appendix", 1, 2)], 4, "guide")
    assert found[1] == PlannedTopic("Appendix", [PlannedLesson("Appendix", 2, 3, [])])


def test_flat_outline_gives_lessons_without_topics():
    found = plan([e("One", 1, 0), e("Two", 1, 2)], 4, "guide")
    assert found == [PlannedTopic("", [PlannedLesson("One", 0, 1, []), PlannedLesson("Two", 2, 3, [])])]


def test_level_three_becomes_headings_of_its_lesson():
    found = plan([e("A", 1, 0), e("A1", 2, 0), e("A1a", 3, 1), e("B", 1, 3), e("B1", 2, 3)], 5, "guide")
    assert found[0].lessons == [PlannedLesson("A1", 0, 2, [("A1a", 1)])]


def test_pages_before_the_first_entry_join_the_first_lesson():
    found = plan([e("One", 1, 2), e("Two", 1, 3)], 4, "guide")
    assert found[0].lessons[0].first == 0


def test_no_entries_is_one_lesson_titled_like_the_file():
    assert plan([], 7, "guide") == [PlannedTopic("", [PlannedLesson("guide", 0, 6, [])])]


def test_plan_caps_topics_and_lessons():
    topics = [x for n in range(101) for x in (e(f"T{n}", 1, 0), e(f"L{n}", 2, 0))]
    lessons = [e(f"L{n}", 1, 0) for n in range(501)]
    for entries in (topics, lessons):
        with pytest.raises(Rejected) as error:
            plan(entries, 1, "guide")
        assert error.value.code == "import_too_big"
