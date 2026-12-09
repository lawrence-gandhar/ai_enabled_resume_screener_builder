"""A PDF's bookmarks as entries, and the topics and lessons a course is made of from them."""

from dataclasses import dataclass, field

from ai_kit.errors import Rejected

MAX_ENTRIES = 600
MAX_TOPICS = 100
MAX_LESSONS = 500
MAX_HEADING_OFFSET = 3


@dataclass(frozen=True)
class Entry:
    title: str
    level: int  # 1 is the top
    page: int  # counted from 0


@dataclass
class PlannedLesson:
    title: str
    first: int  # the pages it takes, both counted from 0 and included
    last: int
    headings: list[tuple[str, int]] = field(default_factory=list)  # deeper entries: title, depth below the lesson


@dataclass
class PlannedTopic:
    title: str  # empty: the lessons sit above the topics
    lessons: list[PlannedLesson]


def _walk(items, level: int = 1):
    for item in items:
        if isinstance(item, list):
            yield from _walk(item, level + 1)
        else:
            yield item, level


def read_outline(reader) -> list[Entry]:
    """The bookmarks in page order; blank titles are dropped and pages kept inside the document."""
    last = max(len(reader.pages) - 1, 0)
    found = []
    for item, level in _walk(reader.outline):
        title = str(item.get("/Title", "")).strip()
        try:
            page = reader.get_destination_page_number(item)
        except Exception:  # a bookmark that points nowhere is of no use
            continue
        if title:
            found.append(Entry(title, level, min(max(page, 0), last)))
    if len(found) > MAX_ENTRIES:
        raise Rejected("import_too_big")
    return sorted(found, key=lambda entry: entry.page)


def plan(entries: list[Entry], page_count: int, fallback_title: str) -> list[PlannedTopic]:
    """Topics and lessons for the entries; no entries make one lesson of the whole PDF."""
    if not entries:
        return [PlannedTopic("", [PlannedLesson(fallback_title, 0, max(page_count - 1, 0))])]
    levels = [entry.level for entry in entries]
    guided = levels.count(1) >= 2 and 2 in levels
    topics: list[PlannedTopic] = []
    for index, entry in enumerate(entries):
        if guided and entry.level == 1:
            following = next((later for later in entries[index + 1:] if later.level <= 2), None)
            children = following is not None and following.level == 2
            topics.append(PlannedTopic(entry.title, []))
            if not children or following.page > entry.page:  # its own pages, before its first lesson
                topics[-1].lessons.append(PlannedLesson(entry.title, entry.page, entry.page))
            continue
        if not topics:
            topics.append(PlannedTopic("", []))
        lesson_level = 2 if guided else 1
        if entry.level <= lesson_level:
            topics[-1].lessons.append(PlannedLesson(entry.title, entry.page, entry.page))
            continue
        if not topics[-1].lessons:
            topics[-1].lessons.append(PlannedLesson(topics[-1].title or entry.title, entry.page, entry.page))
        topics[-1].lessons[-1].headings.append((entry.title, min(entry.level - lesson_level, MAX_HEADING_OFFSET)))
    lessons = [lesson for topic in topics for lesson in topic.lessons]
    if len(topics) > MAX_TOPICS or len(lessons) > MAX_LESSONS:
        raise Rejected("import_too_big")
    for lesson, following in zip(lessons, lessons[1:] + [None]):
        lesson.last = max(lesson.first, following.first - 1) if following else max(page_count - 1, lesson.first)
    lessons[0].first = 0
    return topics
