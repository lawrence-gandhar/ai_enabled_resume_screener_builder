"""Importing a PDF into a course: the request that starts it and the job that does the work."""

import asyncio
import io
import json
from collections.abc import Callable
from pathlib import PurePosixPath

from ai_kit.errors import Rejected
from ai_kit.files import FileStore, check_pdf, clean_filename
from ai_kit.jobs import guarded, submit, JobQueue
from pypdf import PdfReader
from service_kit.audit.service import AuditService
from service_kit.columns import new_id

from app.modules.academy.courses.pdf_import.clean import Cleaner, contents_outline
from app.modules.academy.courses.pdf_import.convert import page_images, text_of
from app.modules.academy.courses.pdf_import.outline import plan, read_outline
from app.modules.academy.courses.service import CourseService
from app.modules.academy.models import ImportJob
from app.modules.academy.repository import Repository

KIND = "academy.import"
MIN_TEXT = 20  # characters a section needs to be a lesson, unless it has pictures
MAX_TITLE = 200
IMAGE_URL = "/academy/images/"


def _open(data: bytes) -> PdfReader:
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise Rejected("unreadable_pdf")
        len(reader.pages)  # reading the page tree is where a damaged file shows
    except Rejected:
        raise
    except Exception:
        raise Rejected("unreadable_pdf") from None
    return reader


def _title(title: str) -> str:
    return " ".join(title.split())[:MAX_TITLE] or "Untitled"


def mark_headings(blocks: list[dict], headings: list[tuple[str, int]]) -> list[dict]:
    """Paragraphs that are one of the lesson's deeper bookmarks become headings."""
    wanted = {" ".join(title.lower().split()): min(depth + 1, 3) for title, depth in headings}
    for block in blocks:
        text = " ".join(str(block["data"].get("text", "")).lower().split()) if block["type"] in ("paragraph", "header") else ""
        if text in wanted:
            block["type"], block["data"] = "header", {"text": block["data"]["text"], "level": wanted[text]}
    return blocks


class ImportService:
    def __init__(self, repository: Repository, courses: CourseService, files: FileStore, queue: JobQueue,
                 cleaner: Cleaner, audit: AuditService, max_mb: Callable[[], int], max_pages: Callable[[], int]) -> None:
        self._repository, self._courses, self._files, self._queue = repository, courses, files, queue
        self._cleaner, self._audit, self._max_mb, self._max_pages = cleaner, audit, max_mb, max_pages

    async def latest(self, owner_id: str, course_id: str) -> ImportJob | None:
        """The course's newest import, for its author only."""
        row = await self._repository.latest_import(course_id)
        return row if row is not None and row.owner_id == owner_id else None

    async def start(self, owner_id: str, who: str, course_id: str, filename: str, data: bytes) -> ImportJob | None:
        course = await self._courses.editable(owner_id, course_id)
        if course is None:
            return None
        if await self._repository.running_import(course_id) is not None:
            raise Rejected("import_busy")
        check_pdf(data, self._max_mb())
        reader = await asyncio.to_thread(_open, data)
        if len(reader.pages) > self._max_pages():
            raise Rejected("too_many_pages")
        row = ImportJob(id=new_id(), course_id=course_id, owner_id=owner_id, who=who, filename=clean_filename(filename))
        self._files.save(row.id, data)
        try:
            await self._repository.add(row)
        except BaseException:
            self._files.delete(row.id)
            raise
        await submit(self._queue, self._repository, row, KIND)
        await self._audit.record(who, "course.import", course.title, "success", {"course_id": course_id})
        return await self._repository.get(ImportJob, row.id)

    async def run(self, import_id: str) -> None:
        """The job: does nothing unless the import is still waiting, so a second delivery is harmless."""
        row = await self._repository.get(ImportJob, import_id)
        if row is None or row.status != "queued":
            return
        try:
            await guarded(self._repository, ImportJob, import_id, KIND, lambda: self._work(row))
        finally:
            self._files.delete(import_id)

    async def _work(self, row: ImportJob) -> None:
        reader = await asyncio.to_thread(_open, self._files.read(row.id))
        count = len(reader.pages)
        if len((await asyncio.to_thread(text_of, reader, 0, count - 1)).strip()) < MIN_TEXT:
            raise Rejected("no_text")
        entries = await asyncio.to_thread(read_outline, reader)
        if not entries:
            pages = await asyncio.to_thread(lambda: [text_of(reader, n, n) for n in range(count)])
            entries = await contents_outline(self._cleaner.model, pages)
        stem = PurePosixPath(row.filename).stem
        topics = lessons = plain = 0
        for planned in plan(entries, count, stem):
            topic_id = ""
            for lesson in planned.lessons:
                text = await asyncio.to_thread(text_of, reader, lesson.first, lesson.last)
                pictures = await asyncio.to_thread(page_images, reader, lesson.first, lesson.last)
                if len(text.strip()) < MIN_TEXT and not pictures:
                    continue
                if planned.title and not topic_id:
                    topic = await self._courses.add_topic(row.owner_id, row.who, row.course_id, _title(planned.title))
                    if topic is None:
                        raise Rejected("not_editable")
                    topic_id, topics = topic.id, topics + 1
                title = _title(lesson.title)
                blocks, tidied = await self._cleaner.clean(title, text)
                blocks = mark_headings(blocks, lesson.headings) + await self._images(row, pictures)
                content = json.dumps({"blocks": blocks})
                if await self._courses.add_lesson(row.owner_id, row.who, row.course_id, title, topic_id, content) is None:
                    raise Rejected("not_editable")
                lessons, plain = lessons + 1, plain + (0 if tidied else 1)
                await self._repository.change(ImportJob, row.id, topics=topics, lessons=lessons, plain=plain)
        if not lessons:
            raise Rejected("no_text")
        await self._repository.change(ImportJob, row.id, status="done")

    async def _images(self, row: ImportJob, pictures: list[tuple[bytes, str]]) -> list[dict]:
        """Keep each picture for the course; one the course refuses is left out."""
        blocks = []
        for data, _ in pictures:
            try:
                image_id = await self._courses.add_image(row.owner_id, row.course_id, data)
            except Rejected as refusal:
                if refusal.code == "not_editable":
                    raise
                continue
            if image_id:
                blocks.append({"type": "image", "data": {"file": {"url": IMAGE_URL + image_id}, "caption": ""}})
        return blocks
