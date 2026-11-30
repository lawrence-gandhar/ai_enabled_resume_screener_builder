import asyncio

from sqlalchemy import select

from service_kit.audit.models import AuditEvent
from service_kit.audit.repository import SqlAuditRepository
from service_kit.audit.service import AuditService
from service_kit.db import Base, create_engine_and_sessions
from app.modules.data_management.permissions import Actor, AdminOnlyChecker, Permission
from app.seed import seed


def test_record_persists_with_sensitive_detail_masked(tmp_path):
    async def run():
        engine, sessions = create_engine_and_sessions(f"sqlite+aiosqlite:///{tmp_path}/a.db")
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        service = AuditService(SqlAuditRepository(sessions))
        await service.record("admin", "login", "session", "success", {"password": "p", "ip": "10.0.0.1"})
        async with sessions() as session:
            events = (await session.scalars(select(AuditEvent))).all()
        await engine.dispose()
        return events

    [event] = asyncio.run(run())
    assert (event.actor, event.action, event.target, event.outcome) == ("admin", "login", "session", "success")
    assert event.detail == {"password": "***", "ip": "10.0.0.1"}
    assert event.occurred_at is not None


def test_overlong_values_are_trimmed_to_column_size():
    saved = []

    class Memory:
        async def add(self, event):
            saved.append(event)

    asyncio.run(AuditService(Memory()).record("a" * 500, "login", "session", "failure"))
    assert len(saved[0].actor) == 150


def test_only_admin_is_allowed():
    checker = AdminOnlyChecker()
    for permission in Permission:
        assert checker.allows(Actor("admin", is_admin=True), permission, "x")
        assert not checker.allows(Actor("someone", is_admin=False), permission, "x")
        assert not checker.allows(None, permission, "x")


def test_empty_seeder_can_run_repeatedly():
    assert seed() == 0
    assert seed() == 0
