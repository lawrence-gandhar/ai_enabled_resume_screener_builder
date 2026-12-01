import asyncio

import pytest
from service_kit.db import Base, create_engine_and_sessions

from app.config import load_settings
from app.modules.interview_management.container import build_services
from tests.resume_builder.fakes import FakeEmbedder, FakeModel, MemoryVectorStore, RecordingQueue


class NoRequirements:
    """For tests of documents alone."""

    async def list(self):
        return []

    async def find(self, requirement_id):
        return None


class World:
    def __init__(self, settings_values):
        self.settings = load_settings(**settings_values)
        self.embedder, self.queue, self.vectors = FakeEmbedder(), RecordingQueue(), MemoryVectorStore()
        self.model, self.requirements = FakeModel(), NoRequirements()

    def services(self, sessions, audit):
        return build_services(self.settings, sessions, audit, requirements=self.requirements, queue=self.queue,
                              embedder=self.embedder, model=self.model, vectors=self.vectors)


@pytest.fixture
def world(settings_values):
    return World(settings_values)


@pytest.fixture
def run(world):
    """Run an async scenario against real services on a throwaway database."""
    def runner(scenario):
        async def main():
            from service_kit.audit.repository import SqlAuditRepository
            from service_kit.audit.service import AuditService

            engine, sessions = create_engine_and_sessions(world.settings.database_url.get_secret_value())
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            try:
                return await scenario(world.services(sessions, AuditService(SqlAuditRepository(sessions))))
            finally:
                await engine.dispose()

        return asyncio.run(main())

    return runner
