import asyncio

import pytest
from sqlalchemy import select

from service_kit.audit.models import AuditEvent
from service_kit.audit.repository import SqlAuditRepository
from service_kit.audit.service import AuditService
from app.modules.data_management.connections.models import DatabaseConnection
from app.modules.data_management.connections.repository import SqlConnectionRepository
from app.modules.data_management.connections.service import ConnectionService, InvalidConnection
from app.modules.data_management.connections.target import TargetGuard
from service_kit.db import Base, create_engine_and_sessions
from app.modules.data_management.security.crypto import AesGcmCipher
from tests.data_management.fakes import FakeAdapter, form, resolve


@pytest.fixture
def run(tmp_path):
    def runner(scenario, allowed_hosts=()):
        async def main():
            engine, sessions = create_engine_and_sessions(f"sqlite+aiosqlite:///{tmp_path}/s.db")
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            adapter = FakeAdapter()
            service = ConnectionService(
                SqlConnectionRepository(sessions), AesGcmCipher({"k": b"k" * 32}, "k"), {"postgresql": adapter},
                AuditService(SqlAuditRepository(sessions)),
                TargetGuard("postgres", 5432, allowed_hosts, resolve))
            try:
                return await scenario(service, adapter, sessions)
            finally:
                await engine.dispose()

        return asyncio.run(main())

    return runner


def test_password_is_stored_encrypted_and_status_starts_untested(run):
    async def scenario(service, adapter, sessions):
        created = await service.create("admin", form())
        async with sessions() as session:
            row = await session.get(DatabaseConnection, created.id)
        return created, row

    created, row = run(scenario)
    assert row.status == "untested" and "s3cret-value" not in row.password_token
    assert not hasattr(created, "password")


@pytest.mark.parametrize(("field", "value"), [
    ("name", " "), ("host", ""), ("host", "a,b"), ("host", "/var/run/postgresql"), ("host", "a b"),
    ("port", "0"), ("port", "70000"), ("port", "abc"), ("database", "host=evil"), ("database", "postgres://x"),
    ("username", ""), ("password", ""), ("tls_mode", "sometimes"), ("engine", "mongodb"),
    ("ca_certificate", "not a certificate"), ("name", "n" * 101), ("host", "x\x00y"),
])
def test_invalid_input_names_the_field(run, field, value):
    async def scenario(service, *_):
        with pytest.raises(InvalidConnection) as error:
            await service.create("admin", form(**{field: value}))
        return error.value.errors, await service.list()

    errors, saved = run(scenario)
    assert field in errors and saved == []


def test_names_are_unique_ignoring_case(run):
    async def scenario(service, *_):
        await service.create("admin", form())
        with pytest.raises(InvalidConnection) as error:
            await service.create("admin", form(name="hr SYSTEM"))
        return error.value.errors

    assert "name" in run(scenario)


def test_successful_test_marks_connection_usable_and_sends_decrypted_password(run):
    async def scenario(service, adapter, _):
        created = await service.create("admin", form())
        result = await service.test_saved("admin", created.id)
        return result, await service.get(created.id), adapter.calls[0]

    result, saved, params = run(scenario)
    assert result.ok and saved.status == "ok" and saved.usable and saved.server_version == "PostgreSQL 16.4"
    assert params.password == "s3cret-value" and params.address == "10.9.9.9"
    assert "s3cret-value" not in repr(params)


def test_failed_test_records_a_stable_code(run):
    async def scenario(service, adapter, _):
        created = await service.create("admin", form())
        adapter.failure = "authentication_failed"
        result = await service.test_saved("admin", created.id)
        return result, await service.get(created.id)

    result, saved = run(scenario)
    assert not result.ok and result.code == "authentication_failed" and result.stage == "login"
    assert saved.status == "failed" and saved.last_error_code == "authentication_failed" and not saved.usable


def test_blank_password_on_edit_keeps_the_stored_one(run):
    async def scenario(service, adapter, _):
        created = await service.create("admin", form())
        await service.test_saved("admin", created.id)
        await service.update("admin", created.id, form(name="Renamed", password=""))
        renamed = await service.get(created.id)
        await service.test_saved("admin", created.id)
        return renamed, adapter.calls[-1]

    renamed, params = run(scenario)
    assert renamed.status == "ok" and params.password == "s3cret-value"


@pytest.mark.parametrize(("field", "value"), [
    ("host", "attacker.example.com"), ("port", "6000"), ("username", "other"), ("tls_mode", "disable")])
def test_stored_password_is_never_sent_somewhere_new(run, field, value):
    async def scenario(service, adapter, _):
        created = await service.create("admin", form())
        changed = form(password="", **{field: value})
        with pytest.raises(InvalidConnection) as error:
            await service.update("admin", created.id, changed)
        with pytest.raises(InvalidConnection):
            await service.test_form("admin", changed, created.id)
        return error.value.errors, adapter.calls

    errors, calls = run(scenario)
    assert "password" in errors and calls == []


def test_changing_the_destination_requires_a_new_test(run):
    async def scenario(service, *_):
        created = await service.create("admin", form())
        await service.test_saved("admin", created.id)
        await service.update("admin", created.id, form(database="other", password=""))
        return await service.get(created.id)

    assert run(scenario).status == "untested"


@pytest.mark.parametrize("host", ["postgres", "alias-of-own"])
def test_the_applications_own_database_is_refused(run, host):
    async def scenario(service, adapter, _):
        result = await service.test_form("admin", form(host=host))
        return result, adapter.calls

    result, calls = run(scenario)
    assert result.code == "host_not_allowed" and calls == []


@pytest.mark.parametrize(("host", "code"), [("nowhere", "host_not_found"), ("db.example.com", "host_not_allowed")])
def test_unresolvable_and_unlisted_hosts_are_refused(run, host, code):
    async def scenario(service, *_):
        return await service.test_form("admin", form(host=host))

    assert run(scenario, allowed_hosts=() if host == "nowhere" else ("only.example.com",)).code == code


def test_disabled_connection_is_not_usable_and_delete_removes_it(run):
    async def scenario(service, *_):
        created = await service.create("admin", form())
        await service.test_saved("admin", created.id)
        await service.set_enabled("admin", created.id, False)
        disabled = await service.get(created.id)
        await service.delete("admin", created.id)
        return disabled, await service.list()

    disabled, remaining = run(scenario)
    assert not disabled.usable and remaining == []


def test_changes_and_tests_are_audited_without_the_password(run):
    async def scenario(service, _, sessions):
        created = await service.create("admin", form(tls_mode="disable"))
        await service.test_saved("admin", created.id)
        await service.delete("admin", created.id)
        async with sessions() as session:
            return (await session.scalars(select(AuditEvent).order_by(AuditEvent.id))).all()

    events = run(scenario)
    assert [e.action for e in events] == ["connection.create", "connection.test", "connection.delete"]
    assert events[0].detail["tls_mode"] == "disable"
    assert "s3cret-value" not in str([e.detail for e in events])


def test_missing_password_is_reported_with_the_other_problems(run):
    async def scenario(service, *_):
        with pytest.raises(InvalidConnection) as error:
            await service.create("admin", form(host="", password=""))
        return error.value.errors

    assert set(run(scenario)) == {"host", "password"}
