import asyncio
from datetime import datetime
from types import SimpleNamespace

import pytest
from service_kit.audit.repository import SqlAuditRepository
from service_kit.audit.service import AuditService
from service_kit.db import Base, create_engine_and_sessions

from app.config import load_settings
from app.module import AttemptView, RequirementInfo, StudyDocument
from app.modules.staff_learning import models as staff_models  # noqa: F401  (registers the tables)
from app.modules.staff_learning.domains.service import DomainService
from app.modules.staff_learning.materials.service import MaterialService
from app.modules.staff_learning.progress.service import ProgressService
from app.modules.staff_learning.repository import Repository


class Requirements:
    """An in-memory requirement directory; the newest is first, as the real one lists them."""

    def __init__(self, *ids):
        self.items = [RequirementInfo(i, f"Role {i}", "", ("Python",), (), 7) for i in ids]

    async def list(self):
        return list(self.items)

    async def find(self, requirement_id):
        return next((r for r in self.items if r.id == requirement_id), None)


def attempt(requirement_id="a", tenths=75, when=datetime(2026, 1, 10), status="submitted", passed=True, number=1):
    """A finished (or, with status "open", running) attempt as the gateway lists it."""
    done = status != "open"
    return AttemptView(
        f"{requirement_id}-{number}-{when:%Y%m%d%H%M}", requirement_id, f"Role {requirement_id}", number, status,
        None, 10, tenths if done else None, passed, when, when if done else None, 0)


class FakeGateway:
    """The exam gateway's reading methods, answering from lists a test fills in."""

    def __init__(self):
        self.by_participant: dict[str, list[AttemptView]] = {}
        self.docs: list[StudyDocument] = []
        self.files: dict[str, tuple[str, bytes]] = {}
        self.staff: list[tuple[str, str]] = []

    async def attempts(self, participant_id):
        return list(self.by_participant.get(participant_id, []))

    async def documents(self, requirement_ids):
        wanted = set(requirement_ids)
        return [d for d in self.docs if wanted & set(d.requirement_ids)]

    async def document_file(self, document_id):
        return self.files.get(document_id)

    async def staff_members(self):
        return list(self.staff)


@pytest.fixture
def requirements():
    return Requirements("a", "b", "c")


@pytest.fixture
def run(settings_values, requirements):
    """Run an async scenario against the module's services on a throwaway database."""
    def runner(scenario):
        async def main():
            settings = load_settings(**settings_values)
            engine, sessions = create_engine_and_sessions(settings.database_url.get_secret_value())
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            try:
                audit = AuditService(SqlAuditRepository(sessions))
                repository = Repository(sessions)
                gateway = FakeGateway()
                domains = DomainService(repository, requirements, audit)
                return await scenario(SimpleNamespace(
                    sessions=sessions, repository=repository, requirements=requirements, audit=audit,
                    domains=domains, gateway=gateway, progress=ProgressService(gateway, domains),
                    materials=MaterialService(gateway, repository, domains, audit)))
            finally:
                await engine.dispose()

        return asyncio.run(main())

    return runner
