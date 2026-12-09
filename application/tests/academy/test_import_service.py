"""Importing a PDF into a course: starting it, and the job that makes the topics and lessons."""

import asyncio
import io

import pypdf
import pytest
from ai_kit.errors import Rejected
from ai_kit.files import FileStore

from app.modules.academy.courses.pdf_import.clean import Cleaned, CleanBlock, Cleaner, ContentsEntry, ContentsReply
from app.modules.academy.courses.pdf_import.service import ImportService
from app.modules.academy.models import ImportJob
from tests.academy.conftest import add_page
from tests.academy.pdf_fixtures import make_pdf, pages

BODY = "<p>This part of the guide explains the matter at some length for you.</p>"
GUIDE = make_pdf(pages(f"<h1>Basics</h1>{BODY}", f"<h2>Install</h2>{BODY}", f"<h2>Configure</h2>{BODY}",
                       f"<h1>Advanced</h1>{BODY}", f"<h2>Tuning</h2>{BODY}"))


async def echo(system, user, schema):
    """A model that returns the section's own paragraphs, as a good one would."""
    if schema is ContentsReply:
        return ContentsReply(entries=[])
    text = user.split("\n\n", 1)[1]
    return Cleaned(blocks=[CleanBlock(type="paragraph", text=" ".join(part.split()))
                           for part in text.split("\n\n") if part.strip()])


def started(s, data=GUIDE, owner="a", name="guide.pdf"):
    async def go():
        course = await s.courses.create(owner, "Ann", "Course", "d", s.general)
        row = await s.imports.start(owner, "Ann", course.id, name, data)
        return course, row

    return go()


def outline(s, course_id):
    async def read():
        view = await s.courses.view("a", course_id)
        topics = {t.id: t.title for t in view.topics}
        return [(topics.get(lesson.lesson.topic_id, ""), lesson.lesson.title) for lesson in view.lessons]

    return read()


def test_start_saves_row_queues_job_and_keeps_file(run):
    async def scenario(s):
        course, row = await started(s)
        assert (row.status, row.course_id, row.filename) == ("queued", course.id, "guide.pdf")
        assert s.queue.sent == [("academy.import", row.id)]
        assert s.folder.joinpath("imports", f"{row.id}.pdf").read_bytes() == GUIDE

    run(scenario)


def encrypted() -> bytes:
    writer = pypdf.PdfWriter()
    writer.add_blank_page(200, 200)
    writer.encrypt("secret")
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


@pytest.mark.parametrize("data, code", [(b"hello", "not_pdf"), (b"%PDF-1.4 broken", "unreadable_pdf"),
                                        (encrypted(), "unreadable_pdf")])
def test_start_refuses_files_that_are_not_readable_pdfs(run, data, code):
    async def scenario(s):
        with pytest.raises(Rejected) as error:
            await started(s, data)
        assert error.value.code == code

    run(scenario)


def test_start_refuses_a_pdf_that_is_too_large_or_has_too_many_pages(run):
    async def scenario(s):
        course = await s.courses.create("a", "Ann", "Course", "d", s.general)
        for size, limit, code in ((0, 300, "too_large"), (100, 2, "too_many_pages")):
            service = ImportService(s.repository, s.courses, FileStore(s.folder / "other"), s.queue,
                                    Cleaner(s.model, 8192), s.audit, lambda size=size: size, lambda limit=limit: limit)
            with pytest.raises(Rejected) as error:
                await service.start("a", "Ann", course.id, "g.pdf", GUIDE)
            assert error.value.code == code

    run(scenario)


def test_start_refuses_a_second_import_while_one_runs(run):
    async def scenario(s):
        course, _ = await started(s)
        with pytest.raises(Rejected) as error:
            await s.imports.start("a", "Ann", course.id, "again.pdf", GUIDE)
        assert error.value.code == "import_busy"

    run(scenario)


def test_start_for_someone_elses_course_is_none(run):
    async def scenario(s):
        course = await s.courses.create("a", "Ann", "Course", "d", s.general)
        assert await s.imports.start("b", "Bob", course.id, "g.pdf", GUIDE) is None
        assert await s.imports.latest("b", course.id) is None

    run(scenario)


def test_start_refuses_a_course_the_author_cannot_edit(run):
    async def scenario(s):
        course = await s.courses.create("a", "Ann", "Course", "d", s.general)
        await add_page(s, "a", "Ann", course.id, "L")
        await s.reviews.move(course.id, viewer="a", admin=False, who="Ann", action="submit")
        with pytest.raises(Rejected) as error:
            await s.imports.start("a", "Ann", course.id, "g.pdf", GUIDE)
        assert error.value.code == "not_editable"

    run(scenario)


def test_run_creates_topics_and_lessons_from_bookmarks(run):
    async def scenario(s):
        s.model.handler = echo
        course, row = await started(s)
        await s.imports.run(row.id)
        assert await outline(s, course.id) == [("Basics", "Basics"), ("Basics", "Install"), ("Basics", "Configure"),
                                               ("Advanced", "Advanced"), ("Advanced", "Tuning")]
        view = await s.courses.view("a", course.id)
        assert "explains the matter" in view.lessons[1].lesson.content
        done = await s.imports.latest("a", course.id)
        assert (done.status, done.topics, done.lessons, done.plain) == ("done", 2, 5, 0)

    run(scenario)


def test_run_without_bookmarks_makes_one_lesson(run):
    async def scenario(s):
        course, row = await started(s, make_pdf(BODY), name="manual.pdf")
        await s.imports.run(row.id)
        assert await outline(s, course.id) == [("", "manual")]

    run(scenario)


def test_run_uses_the_printed_contents_when_there_are_no_bookmarks(run):
    async def scenario(s):
        async def handler(system, user, schema):
            if schema is ContentsReply:
                return ContentsReply(entries=[ContentsEntry(title="Alpha", level=1), ContentsEntry(title="Beta", level=1)])
            return await echo(system, user, schema)

        s.model.handler = handler
        data = make_pdf(pages("<p>Contents: Alpha, Beta and nothing else in this document.</p>",
                              f"<p>Alpha</p>{BODY}", f"<p>Beta</p>{BODY}"))
        course, row = await started(s, data)
        await s.imports.run(row.id)
        assert await outline(s, course.id) == [("", "Alpha"), ("", "Beta")]

    run(scenario)


def test_run_without_a_model_still_finishes_with_plain_sections(run):
    async def scenario(s):
        course, row = await started(s)
        await s.imports.run(row.id)
        done = await s.imports.latest("a", course.id)
        assert (done.status, done.lessons, done.plain) == ("done", 5, 5)

    run(scenario)


def test_run_marks_failed_when_the_pdf_has_no_text(run):
    async def scenario(s):
        course, row = await started(s, make_pdf("<p> </p>"))
        await s.imports.run(row.id)
        done = await s.imports.latest("a", course.id)
        assert (done.status, done.error_code) == ("failed", "no_text")

    run(scenario)


def test_run_stops_when_course_stops_being_editable(run):
    async def scenario(s):
        course = await s.courses.create("a", "Ann", "Course", "d", s.general)
        await add_page(s, "a", "Ann", course.id, "Mine")
        row = await s.imports.start("a", "Ann", course.id, "guide.pdf", GUIDE)
        calls = []

        async def handler(system, user, schema):
            calls.append(1)
            if len(calls) == 2:
                await s.reviews.move(course.id, viewer="a", admin=False, who="Ann", action="submit")
            return await echo(system, user, schema)

        s.model.handler = handler
        await s.imports.run(row.id)
        done = await s.imports.latest("a", course.id)
        assert (done.status, done.error_code, done.lessons) == ("failed", "not_editable", 1)
        assert [title for _, title in await outline(s, course.id)] == ["Mine", "Basics"]

    run(scenario)


def test_second_delivery_does_nothing(run):
    async def scenario(s):
        s.model.handler = echo
        course, row = await started(s)
        await s.imports.run(row.id)
        await s.imports.run(row.id)
        assert len(await outline(s, course.id)) == 5

    run(scenario)


def test_file_is_deleted_after_success_and_failure(run):
    async def scenario(s):
        _, good = await started(s)
        await s.imports.run(good.id)
        course = await s.courses.create("a", "Ann", "Other", "d", s.general)
        bad = await s.imports.start("a", "Ann", course.id, "blank.pdf", make_pdf("<p> </p>"))
        await s.imports.run(bad.id)
        assert not list(s.folder.joinpath("imports").glob("*.pdf"))

    run(scenario)


def test_titles_are_kept_in_range(run):
    async def scenario(s):
        long = "T" * 500
        course, row = await started(s, make_pdf(pages(f"<h1>{long}</h1>{BODY}", f"<h1>Next</h1>{BODY}")))
        await s.imports.run(row.id)
        assert max(len(title) for _, title in await outline(s, course.id)) <= 200

    run(scenario)


def test_import_keeps_pictures_as_image_blocks(run):
    async def scenario(s):
        import base64
        from PIL import Image

        buffer = io.BytesIO()
        Image.effect_noise((200, 200), 80).convert("RGB").save(buffer, "PNG")
        source = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
        course, row = await started(s, make_pdf(f'{BODY}<img src="{source}">'))
        await s.imports.run(row.id)
        view = await s.courses.view("a", course.id)
        assert '"type": "image"' in view.lessons[0].lesson.content

    run(scenario)
