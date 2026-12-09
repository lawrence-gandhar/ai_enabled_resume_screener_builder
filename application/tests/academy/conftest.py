import html
import json
import asyncio
from types import SimpleNamespace

import pytest
from ai_kit.files import FileStore
from service_kit.audit.repository import SqlAuditRepository
from service_kit.audit.service import AuditService
from service_kit.db import Base, create_engine_and_sessions
from sqlalchemy import select

from app.config import load_settings
from app.modules.academy.admin.analytics import AnalyticsService
from app.modules.academy.admin.service import AdminService
from app.modules.academy import models as academy_models  # noqa: F401  (registers the tables)
from app.modules.academy.categories.admin import CategoryAdminService
from app.modules.academy.categories.service import CategoryService
from app.modules.academy.courses.pdf_import.clean import Cleaner
from app.modules.academy.courses.pdf_import.service import ImportService
from app.modules.academy.courses.service import CourseService
from ai_kit.llm.base import ModelError
from app.modules.academy.learning.service import EnrolmentService
from app.modules.academy.ratings.service import RatingService
from app.modules.academy.repository import Repository
from app.modules.academy.resources.service import ResourceService
from app.modules.academy.reviews.service import ReviewService
from app.modules.academy.statuses.seed import SEED_STATUSES, SEED_TRANSITIONS
from app.modules.academy.statuses.service import StatusService


class RecordingQueue:
    """A job queue that remembers what was queued."""

    def __init__(self):
        self.sent = []

    async def enqueue(self, kind, item_id):
        self.sent.append((kind, item_id))


class FakeModel:
    """A language model whose answer a test sets; by default it is unavailable."""

    def __init__(self):
        async def unavailable(system, user, schema):
            raise ModelError("model_unavailable")

        self.handler = unavailable

    async def generate(self, system, user, schema):
        return await self.handler(system, user, schema)


@pytest.fixture
def run(settings_values, tmp_path):
    """Run an async scenario against the Academy's services on a throwaway database."""
    def runner(scenario):
        async def main():
            settings = load_settings(**settings_values)
            engine, sessions = create_engine_and_sessions(settings.database_url.get_secret_value())
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            general = academy_models.Category(name="General")
            async with sessions() as session:
                session.add_all([academy_models.CourseStatus(
                    key=key, label=label, tone=tone, sort=sort, in_catalog=in_catalog,
                    author_can_edit=author_can_edit, is_initial=is_initial, awaiting_review=awaiting_review)
                    for key, label, tone, sort, in_catalog, author_can_edit, is_initial,
                         awaiting_review in SEED_STATUSES])
                session.add(general)
                await session.flush()
                ids = {status.key: status.id for status in (await session.scalars(
                    select(academy_models.CourseStatus))).all()}
                session.add_all([academy_models.StatusTransition(
                    action=action, label=label, from_status_id=ids[source], to_status_id=ids[target], role=role,
                    needs_feedback=feedback, sort=sort)
                    for action, label, source, target, role, feedback, sort in SEED_TRANSITIONS])
                await session.commit()
                general_id = general.id
                transition_ids = {(t.action, t.from_status_id, t.role): t.id for t in (await session.scalars(
                    select(academy_models.StatusTransition))).all()}
            try:
                audit = AuditService(SqlAuditRepository(sessions))
                repository = Repository(sessions)
                folder = tmp_path / "academy-files"
                files = FileStore(folder)
                images = FileStore(folder / "images", suffix="")
                resources = ResourceService(repository, files, audit)
                statuses = StatusService(repository)
                categories = CategoryService(repository)
                staff = []

                async def staff_members():
                    return list(staff)

                exams = SimpleNamespace(staff_members=staff_members)
                model, queue = FakeModel(), RecordingQueue()
                courses = CourseService(repository, resources, statuses, categories, audit, images)
                imports = ImportService(repository, courses, FileStore(folder / "imports"), queue,
                                        Cleaner(model, 8192), audit, lambda: 100, lambda: 300)
                return await scenario(SimpleNamespace(
                    staff=staff, exams=exams, general=general_id, statuses=statuses, categories=categories,
                    category_admin=CategoryAdminService(repository, audit),
                    admin=AdminService(repository, audit, exams, statuses, categories, images),
                    analytics=lambda today=None: AnalyticsService(repository, statuses, categories, *([lambda: today] if today else [])),
                    ids=ids, transitions=transition_ids, reviews=ReviewService(repository, statuses, audit, exams),
                    repository=repository, audit=audit, files=files, folder=folder, images=images, resources=resources,
                    courses=courses, imports=imports, model=model, queue=queue,
                    learning=EnrolmentService(repository, audit),
                    ratings=RatingService(repository, audit)))
            finally:
                await engine.dispose()

        return asyncio.run(main())

    return runner


def page_content(note="", resource=""):
    """The editor's JSON for a paragraph and a resource block."""
    blocks = [{"type": "paragraph", "data": {"text": html.escape(note)}}] if note else []
    if resource:
        blocks.append({"type": "resource", "data": {"resource_id": resource}})
    return json.dumps({"blocks": blocks})


async def add_page(s, owner, who, course_id, title, note="n", resource=""):
    return await s.courses.add_lesson(owner, who, course_id, title, content=page_content(note, resource))


async def status_key(ctx, course) -> str:
    """The key of the status row a course is in."""
    return (await ctx.statuses.get(course.status_id)).key


async def approve(ctx, course_id) -> None:
    """Put a course in the catalog the way a real one gets there: the author submits, the Admin approves."""
    course = await ctx.repository.get(academy_models.Course, course_id)
    await ctx.reviews.move(course_id, viewer=course.owner_id, admin=False, who="author", action="submit")
    await ctx.reviews.move(course_id, viewer=None, admin=True, who="Admin", action="approve")


async def unpublish(ctx, course_id) -> None:
    """Take an approved course out of the catalog as the Admin does."""
    await ctx.reviews.move(course_id, viewer=None, admin=True, who="Admin", action="unpublish", feedback="Withdrawn")


def set_status_in_database(web, course_id, key) -> None:
    """Put a course made through the web pages in the named status (the review pages come in a later task)."""
    from sqlalchemy import create_engine, update
    from sqlalchemy.orm import Session

    with Session(create_engine(web.db_url)) as session:
        status_id = session.scalar(select(academy_models.CourseStatus.id).where(academy_models.CourseStatus.key == key))
        session.execute(update(academy_models.Course).where(academy_models.Course.id == course_id).values(status_id=status_id))
        session.commit()


def approve_in_database(web, course_id) -> None:
    set_status_in_database(web, course_id, "approved")


def at(ctx, day):
    """The date-aware services as they behave on a fixed day."""
    resources = ResourceService(ctx.repository, ctx.files, ctx.audit, today=lambda: day)
    return SimpleNamespace(
        resources=resources, learning=EnrolmentService(ctx.repository, ctx.audit, today=lambda: day),
        courses=CourseService(ctx.repository, resources, ctx.statuses, ctx.categories, ctx.audit, ctx.images, today=lambda: day))


def assign_reviewer_in_database(web, course_id, reviewer_id) -> None:
    """Assign a reviewer to a course made through the web pages (the Admin screen comes in a later task)."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    with Session(create_engine(web.db_url)) as session:
        session.add(academy_models.CourseReviewer(course_id=course_id, reviewer_id=reviewer_id))
        session.commit()
