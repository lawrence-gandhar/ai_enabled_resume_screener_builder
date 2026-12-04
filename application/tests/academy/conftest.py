import asyncio
from types import SimpleNamespace

import pytest
from ai_kit.files import FileStore
from service_kit.audit.repository import SqlAuditRepository
from service_kit.audit.service import AuditService
from service_kit.db import Base, create_engine_and_sessions

from app.config import load_settings
from app.modules.academy.admin.service import AdminService
from app.modules.academy import models as academy_models  # noqa: F401  (registers the tables)
from app.modules.academy.courses.service import CourseService
from app.modules.academy.learning.service import EnrolmentService
from app.modules.academy.ratings.service import RatingService
from app.modules.academy.repository import Repository
from app.modules.academy.resources.service import ResourceService


@pytest.fixture
def run(settings_values, tmp_path):
    """Run an async scenario against the Academy's services on a throwaway database."""
    def runner(scenario):
        async def main():
            settings = load_settings(**settings_values)
            engine, sessions = create_engine_and_sessions(settings.database_url.get_secret_value())
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            try:
                audit = AuditService(SqlAuditRepository(sessions))
                repository = Repository(sessions)
                folder = tmp_path / "academy-files"
                files = FileStore(folder)
                resources = ResourceService(repository, files, audit)
                staff = []

                async def staff_members():
                    return list(staff)

                return await scenario(SimpleNamespace(
                    staff=staff, admin=AdminService(repository, audit, SimpleNamespace(staff_members=staff_members)),
                    repository=repository, audit=audit, files=files, folder=folder, resources=resources,
                    courses=CourseService(repository, resources, audit),
                    learning=EnrolmentService(repository, audit),
                    ratings=RatingService(repository, audit)))
            finally:
                await engine.dispose()

        return asyncio.run(main())

    return runner
