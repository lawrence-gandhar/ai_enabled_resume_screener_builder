"""Writing and reading courses and their lessons; moving them between statuses is the reviews' job."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import BinaryIO

from ai_kit.errors import Rejected
from ai_kit.files import FileStore
from service_kit.audit.service import AuditService
from service_kit.columns import new_id

from app.modules.academy.authors import ADMIN
from app.modules.academy.categories.service import CategoryService
from app.modules.academy.clock import utc_today
from app.modules.academy.courses import content as blocks_of
from app.modules.academy.models import Course, CourseStatus, Image, Lesson, Resource, Topic
from app.modules.academy.repository import Repository
from app.modules.academy.resources.service import ResourceService
from app.modules.academy.statuses.service import StatusService


MAX_IMAGE_MB = 5
MAX_VIDEO_MB = 500


@dataclass(frozen=True)
class LessonView:
    lesson: Lesson
    blocks: list[dict]
    resources: dict[str, Resource]  # those the blocks use, by ID


@dataclass(frozen=True)
class CourseView:
    course: Course
    lessons: list[LessonView]
    status: CourseStatus
    available: bool = False  # open for enrolment today: in the catalog and inside its dates
    topics: tuple[Topic, ...] = ()


def frozen(course: Course) -> bool:
    """A published Admin course changes only through its draft."""
    return course.owner_id == ADMIN and course.version > 0


def _title(title: str) -> str:
    title = title.strip()
    if not title:
        raise Rejected("bad_course_title")
    return title


def _topic_title(title: str) -> str:
    title = title.strip()
    if not title:
        raise Rejected("bad_topic_title")
    return title


def _lesson_title(title: str) -> str:
    title = title.strip()
    if not title:
        raise Rejected("bad_lesson")
    return title


def _image_type(data: bytes) -> str:
    if len(data) > MAX_IMAGE_MB * 1024 * 1024:
        raise Rejected("image_too_large")
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    raise Rejected("not_image")


def _video_type(source: BinaryIO) -> str:
    size = source.seek(0, 2)
    source.seek(0)
    head = source.read(12)
    source.seek(0)
    if size > MAX_VIDEO_MB * 1024 * 1024:
        raise Rejected("video_too_large")
    if head[4:8] == b"ftyp" and head[8:12] not in (b"heic", b"heix", b"mif1", b"avif"):  # those are pictures
        return "video/mp4"
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return "video/webm"
    raise Rejected("not_video")


class CourseService:
    def __init__(self, repository: Repository, resources: ResourceService, statuses: StatusService,
                 categories: CategoryService, audit: AuditService, images: FileStore,
                 today: Callable[[], date] = utc_today) -> None:
        self._repository, self._resources, self._statuses = repository, resources, statuses
        self._categories, self._audit, self._today = categories, audit, today
        self._images = images

    async def mine(self, owner_id: str) -> list[tuple[Course, int]]:
        courses = await self._repository.find(Course, Course.owner_id == owner_id, order=Course.created_at.desc())
        return await self._with_counts(courses)

    async def catalog(self, owner_id: str) -> list[tuple[Course, int]]:
        return await self._with_counts(await self._repository.catalog(owner_id, self._today()))

    async def view(self, owner_id: str, course_id: str) -> CourseView | None:
        course = await self._repository.get(Course, course_id)
        if course is None:
            return None
        status = await self._statuses.get(course.status_id)
        available = await self._repository.catalog_visible(course_id, self._today())
        if not (course.owner_id == owner_id or available
                or await self._repository.active_enrolment(owner_id, course_id)
                or await self._repository.is_reviewer(owner_id, course_id)):
            return None
        lessons = []
        for lesson in await self._repository.lessons_of(course_id):
            blocks = blocks_of.loads(lesson.content)
            used = [await self._repository.get(Resource, rid) for rid in blocks_of.resource_ids(blocks)]
            lessons.append(LessonView(lesson, blocks, {resource.id: resource for resource in used if resource}))
        return CourseView(course, lessons, status, available, tuple(await self._repository.topics_of(course_id)))

    async def create(self, owner_id: str, who: str, title: str, description: str,
                     category_id: str) -> Course:
        await self._categories.check(category_id)
        course = Course(id=new_id(), owner_id=owner_id, title=_title(title), description=description.strip(),
                        category_id=category_id, status_id=(await self._statuses.initial()).id)
        await self._repository.add(course)
        await self._log(who, "course.create", course)
        return await self._repository.get(Course, course.id)

    async def update(self, owner_id: str, who: str, course_id: str, title: str, description: str,
                     category_id: str) -> Course | None:
        course = await self._editable_course(owner_id, course_id)
        if course is None:
            return None
        await self._categories.check(category_id, current=course.category_id)
        await self._repository.change(Course, course_id, title=_title(title), description=description.strip(),
                                      category_id=category_id)
        await self._log(who, "course.update", course)
        return await self._repository.get(Course, course_id)

    async def delete(self, owner_id: str, who: str, course_id: str) -> bool:
        course = await self._owned_course(owner_id, course_id)
        if course is None:
            return False
        status = await self._statuses.get(course.status_id)
        if status.in_catalog or not status.author_can_edit or frozen(course) or course.draft_of:
            raise Rejected("not_editable")
        if await self._repository.has_learners(course_id):
            raise Rejected("has_learners")
        for image_id in await self._repository.delete_course(course_id):
            self._images.delete(image_id)
        await self._log(who, "course.delete", course)
        return True

    async def add_lesson(self, owner_id: str, who: str, course_id: str, title: str, topic_id: str = "",
                         content: str = "") -> Lesson | None:
        course = await self._editable_course(owner_id, course_id)
        if course is None:
            return None
        title = _lesson_title(title)
        content, used = await self._content(owner_id, course, content)
        await self._check_topic(course_id, topic_id)
        position = await self._count_in(course_id, topic_id)
        lesson = Lesson(id=new_id(), course_id=course_id, topic_id=topic_id, position=position, title=title,
                        content=content)
        await self._repository.add_lesson(lesson, used)
        await self._log(who, "lesson.change", course)
        return await self._repository.get(Lesson, lesson.id)

    async def update_lesson(self, owner_id: str, who: str, course_id: str, lesson_id: str, title: str,
                            topic_id: str | None = None) -> Lesson | None:
        """A topic ID of None leaves the lesson where it is."""
        course, lesson = await self._editable_lesson(owner_id, course_id, lesson_id)
        if lesson is None:
            return None
        title = _lesson_title(title)
        if topic_id is not None and topic_id != lesson.topic_id:
            await self._check_topic(course_id, topic_id)
            await self._repository.move_to_topic(course_id, lesson_id, topic_id)
        await self._repository.change(Lesson, lesson_id, title=title)
        await self._log(who, "lesson.change", course)
        return await self._repository.get(Lesson, lesson_id)

    async def save_content(self, owner_id: str, who: str, course_id: str, lesson_id: str, content: str) -> bool:
        course, lesson = await self._editable_lesson(owner_id, course_id, lesson_id)
        if lesson is None:
            return False
        content, used = await self._content(owner_id, course, content)
        await self._repository.set_content(lesson_id, content, used)
        await self._log(who, "lesson.change", course)
        return True

    async def add_image(self, owner_id: str, course_id: str, data: bytes) -> str | None:
        """Keep a picture for the course and answer its ID."""
        course = await self._editable_course(owner_id, course_id)
        if course is None:
            return None
        content_type = _image_type(data)
        return await self._keep(course, content_type, lambda media_id: self._images.save(media_id, data))

    async def add_video(self, owner_id: str, course_id: str, source: BinaryIO) -> str | None:
        """Keep an uploaded video for the course and answer its ID."""
        course = await self._editable_course(owner_id, course_id)
        if course is None:
            return None
        content_type = _video_type(source)
        return await self._keep(course, content_type,
                                lambda media_id: self._images.save_stream(media_id, source))

    async def media(self, viewer_id: str, media_id: str, kind: str) -> tuple[str, Path] | None:
        """The type and file of a picture or video (`kind` is image or video), for whoever may open its course."""
        found = await self._repository.get(Image, media_id)
        if found is None or not found.content_type.startswith(f"{kind}/"):
            return None
        path = self._images.path(media_id)
        if await self.view(viewer_id, found.course_id) is None or not path.is_file():
            return None
        return found.content_type, path

    async def _keep(self, course: Course, content_type: str, save: Callable[[str], None]) -> str:
        """Write the file, then its row; a draft's files belong to the live course."""
        media = Image(id=new_id(), course_id=course.draft_of or course.id, content_type=content_type)
        save(media.id)
        try:
            await self._repository.add(media)
        except BaseException:
            self._images.delete(media.id)
            raise
        return media.id

    async def editable(self, owner_id: str, course_id: str) -> Course | None:
        """The author's course if it can be edited now, None if it is not theirs, otherwise Rejected("not_editable")."""
        return await self._editable_course(owner_id, course_id)

    async def add_topic(self, owner_id: str, who: str, course_id: str, title: str) -> Topic | None:
        course = await self._editable_course(owner_id, course_id)
        if course is None:
            return None
        topic = Topic(id=new_id(), course_id=course_id, title=_topic_title(title),
                      position=len(await self._repository.topics_of(course_id)))
        await self._repository.add(topic)
        await self._log(who, "lesson.change", course)
        return await self._repository.get(Topic, topic.id)

    async def rename_topic(self, owner_id: str, who: str, course_id: str, topic_id: str, title: str) -> bool:
        course, topic = await self._editable_topic(owner_id, course_id, topic_id)
        if topic is None:
            return False
        await self._repository.change(Topic, topic_id, title=_topic_title(title))
        await self._log(who, "lesson.change", course)
        return True

    async def delete_topic(self, owner_id: str, who: str, course_id: str, topic_id: str) -> bool:
        course, topic = await self._editable_topic(owner_id, course_id, topic_id)
        if topic is None:
            return False
        if await self._count_in(course_id, topic_id):
            raise Rejected("topic_not_empty")
        await self._repository.delete_topic(course_id, topic_id)
        await self._log(who, "lesson.change", course)
        return True

    async def move_topic(self, owner_id: str, who: str, course_id: str, topic_id: str, direction: str) -> bool:
        course, topic = await self._editable_topic(owner_id, course_id, topic_id)
        if topic is None:
            return False
        await self._swap(Topic, await self._repository.topics_of(course_id), topic_id, direction, who, course)
        return True

    async def delete_lesson(self, owner_id: str, who: str, course_id: str, lesson_id: str) -> bool:
        course, lesson = await self._editable_lesson(owner_id, course_id, lesson_id)
        if lesson is None:
            return False
        if (await self._statuses.get(course.status_id)).in_catalog and (await self._repository.lesson_counts([course_id]))[course_id] == 1:
            raise Rejected("last_lesson")
        await self._repository.delete_lesson(course_id, lesson_id)
        await self._log(who, "lesson.change", course)
        return True

    async def move_lesson(self, owner_id: str, who: str, course_id: str, lesson_id: str, direction: str) -> bool:
        course, lesson = await self._editable_lesson(owner_id, course_id, lesson_id)
        if lesson is None:
            return False
        siblings = [item for item in await self._repository.lessons_of(course_id) if item.topic_id == lesson.topic_id]
        await self._swap(Lesson, siblings, lesson_id, direction, who, course)
        return True

    async def _swap(self, model, items: list, item_id: str, direction: str, who: str, course: Course) -> None:
        index = next(i for i, item in enumerate(items) if item.id == item_id)
        target = index - 1 if direction == "up" else index + 1
        if 0 <= target < len(items):
            await self._repository.swap_positions(model, items[index], items[target])
            await self._log(who, "lesson.change", course)

    async def _count_in(self, course_id: str, topic_id: str) -> int:
        return sum(item.topic_id == topic_id for item in await self._repository.lessons_of(course_id))

    async def _check_topic(self, course_id: str, topic_id: str) -> None:
        if topic_id and topic_id not in {topic.id for topic in await self._repository.topics_of(course_id)}:
            raise Rejected("bad_topic")

    async def _editable_topic(self, owner_id: str, course_id: str, topic_id: str) -> tuple[Course | None, Topic | None]:
        course = await self._editable_course(owner_id, course_id)
        topic = await self._repository.get(Topic, topic_id) if course is not None else None
        return course, topic if topic is not None and topic.course_id == course_id else None

    async def _with_counts(self, courses: list[Course]) -> list[tuple[Course, int]]:
        counts = await self._repository.lesson_counts([c.id for c in courses])
        return [(course, counts.get(course.id, 0)) for course in courses]

    async def _content(self, owner_id: str, course: Course, raw: str) -> tuple[str, list[str]]:
        """The content to store and the resources it uses; both must be the author's and the course's own."""
        blocks = blocks_of.parse(raw)
        used = blocks_of.resource_ids(blocks)
        for resource_id in used:
            resource = await self._repository.get(Resource, resource_id)
            if resource is None or resource.owner_id != owner_id:
                raise Rejected("bad_resource")
        for kind, ids in (("image", blocks_of.image_ids(blocks)), ("video", blocks_of.video_ids(blocks))):
            for media_id in ids:
                media = await self._repository.get(Image, media_id)
                if (media is None or media.course_id != (course.draft_of or course.id)
                        or not media.content_type.startswith(f"{kind}/")):
                    raise Rejected("bad_content")
        return blocks_of.dumps(blocks), used

    async def _owned_course(self, owner_id: str, course_id: str) -> Course | None:
        course = await self._repository.get(Course, course_id)
        return course if course is not None and course.owner_id == owner_id else None

    async def _editable_course(self, owner_id: str, course_id: str) -> Course | None:
        """The author's course, if its status lets the author edit; otherwise Rejected("not_editable")."""
        course = await self._owned_course(owner_id, course_id)
        if course is not None and (frozen(course) or not (await self._statuses.get(course.status_id)).author_can_edit):
            raise Rejected("not_editable")
        return course

    async def _editable_lesson(self, owner_id: str, course_id: str, lesson_id: str) -> tuple[Course | None, Lesson | None]:
        course = await self._editable_course(owner_id, course_id)
        lesson = await self._repository.get(Lesson, lesson_id) if course is not None else None
        return course, lesson if lesson is not None and lesson.course_id == course_id else None

    async def _log(self, who: str, action: str, course: Course) -> None:
        await self._audit.record(who, action, course.title, "success", {"course_id": course.id})
