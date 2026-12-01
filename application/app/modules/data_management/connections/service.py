"""Rules for managing database connections."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import uuid4

from service_kit.audit.service import AuditService
from service_kit.errors import AppError, ErrorCode
from sqlalchemy.exc import IntegrityError

from app.modules.data_management.connections.adapters.base import AdapterError, ConnectionParams, DatabaseAdapter
from app.modules.data_management.connections.form import ConnectionForm, InvalidConnection, parse
from app.modules.data_management.connections.models import DatabaseConnection
from app.modules.data_management.connections.repository import ConnectionRepository
from app.modules.data_management.connections.results import TestOutcome, failure, success
from app.modules.data_management.connections.target import TargetGuard
from app.modules.data_management.security.crypto import DecryptionError, Sealed, SecretCipher

__all__ = ["ConnectionService", "ConnectionView", "InvalidConnection"]

# Changing any of these sends the password somewhere, or in a way, it was not entered for.
_PASSWORD_BOUND = ("engine", "host", "port", "username", "tls_mode", "ca_certificate")
_SETTINGS = (*_PASSWORD_BOUND, "database")


@dataclass(frozen=True)
class ConnectionView:
    """A connection as shown to people. It has no password in any form."""

    id: str
    name: str
    engine: str
    host: str
    port: int
    database: str
    username: str
    tls_mode: str
    ca_certificate: str
    enabled: bool
    status: str
    server_version: str
    last_error_code: str
    last_tested_at: datetime | None

    @property
    def usable(self) -> bool:
        return self.enabled and self.status == "ok"


def _view(record: DatabaseConnection) -> ConnectionView:
    return ConnectionView(**{name: getattr(record, name) for name in ConnectionView.__dataclass_fields__})


class ConnectionService:
    def __init__(self, repository: ConnectionRepository, cipher: SecretCipher,
                 adapters: Mapping[str, DatabaseAdapter], audit: AuditService, guard: TargetGuard) -> None:
        self._repository, self._cipher, self._adapters = repository, cipher, adapters
        self._audit, self._guard = audit, guard

    async def list(self) -> list[ConnectionView]:
        return [_view(record) for record in await self._repository.list()]

    async def get(self, connection_id: str) -> ConnectionView:
        return _view(await self._record(connection_id))

    async def create(self, actor: str, data: dict[str, str]) -> ConnectionView:
        missing = {} if data.get("password") else {"password": "Enter the password."}
        try:
            form = parse(data)
        except InvalidConnection as invalid:
            raise InvalidConnection(invalid.errors | missing) from None
        if missing:
            raise InvalidConnection(missing)
        record = DatabaseConnection(id=uuid4().hex, enabled=True, status="untested", server_version="",
                                    last_error_code="", last_tested_at=None)
        self._apply(record, form)
        await self._save(record)
        await self._log(actor, "create", record)
        return _view(record)

    async def update(self, actor: str, connection_id: str, data: dict[str, str]) -> ConnectionView:
        record = await self._record(connection_id)
        form = parse(data)
        self._require_password_if_redirected(record, form)
        changed = bool(form.password) or any(getattr(record, n) != getattr(form, n) for n in _SETTINGS)
        self._apply(record, form)
        if changed:
            record.status, record.server_version, record.last_error_code = "untested", "", ""
            record.last_tested_at = None
        await self._save(record)
        await self._log(actor, "update", record, password_replaced=bool(form.password))
        return _view(record)

    async def set_enabled(self, actor: str, connection_id: str, enabled: bool) -> ConnectionView:
        record = await self._record(connection_id)
        record.enabled = enabled
        await self._save(record)
        await self._log(actor, "enable" if enabled else "disable", record)
        return _view(record)

    async def delete(self, actor: str, connection_id: str) -> ConnectionView:
        record = await self._record(connection_id)
        await self._repository.delete(connection_id)
        await self._log(actor, "delete", record)
        return _view(record)

    async def test_saved(self, actor: str, connection_id: str) -> TestOutcome:
        record = await self._record(connection_id)
        try:
            password = self._stored_password(record)
        except DecryptionError:
            outcome = failure("password_unreadable")
        else:
            outcome = await self._attempt(record, password)
        record.status = "ok" if outcome.ok else "failed"
        record.server_version, record.last_error_code = outcome.server_version, outcome.code
        record.last_tested_at = datetime.now(UTC)
        await self._save(record)
        await self._log(actor, "test", record, outcome.ok, code=outcome.code)
        return outcome

    async def test_form(self, actor: str, data: dict[str, str], connection_id: str | None = None) -> TestOutcome:
        """Try unsaved settings. Nothing is stored."""
        form = parse(data)
        password = form.password
        if not password:
            if not connection_id:
                raise InvalidConnection({"password": "Enter the password."})
            record = await self._record(connection_id)
            self._require_password_if_redirected(record, form)
            try:
                password = self._stored_password(record)
            except DecryptionError:
                return failure("password_unreadable")
        outcome = await self._attempt(form, password)
        await self._audit.record(actor, "connection.test_unsaved", f"{form.host}:{form.port}",
                                 "success" if outcome.ok else "failure",
                                 {"tls_mode": form.tls_mode, "code": outcome.code})
        return outcome

    async def _attempt(self, settings, password: str) -> TestOutcome:
        try:
            address = await self._guard.address_for(settings.host, settings.port)
            info = await self._adapters[settings.engine].test(ConnectionParams(
                host=settings.host, address=address, port=settings.port, database=settings.database,
                username=settings.username, password=password, tls_mode=settings.tls_mode,
                ca_certificate=settings.ca_certificate))
        except AdapterError as error:
            return failure(error.code)
        return success(info.version, info.latency_ms)

    async def _record(self, connection_id: str) -> DatabaseConnection:
        record = await self._repository.get(connection_id)
        if record is None:
            raise AppError(ErrorCode.NOT_FOUND, "That connection no longer exists", 404)
        return record

    def _stored_password(self, record: DatabaseConnection) -> str:
        return self._cipher.decrypt(Sealed(record.password_token, record.password_key_id), context=record.id)

    def _apply(self, record: DatabaseConnection, form: ConnectionForm) -> None:
        for name in ("name", *_SETTINGS):
            setattr(record, name, getattr(form, name))
        record.name_key = form.name.casefold()
        if form.password:
            sealed = self._cipher.encrypt(form.password, context=record.id)
            record.password_token, record.password_key_id = sealed.token, sealed.key_id

    @staticmethod
    def _require_password_if_redirected(record: DatabaseConnection, form: ConnectionForm) -> None:
        if not form.password and any(getattr(record, n) != getattr(form, n) for n in _PASSWORD_BOUND):
            raise InvalidConnection(
                {"password": "Enter the password again, because the server or security settings changed."})

    async def _save(self, record: DatabaseConnection) -> None:
        try:
            await self._repository.save(record)
        except IntegrityError:
            raise InvalidConnection({"name": "Another connection already uses this name."}) from None

    async def _log(self, actor: str, action: str, record: DatabaseConnection, ok: bool = True, **detail) -> None:
        await self._audit.record(
            actor, f"connection.{action}", record.name, "success" if ok else "failure",
            {"connection_id": record.id, "host": record.host, "port": record.port,
             "tls_mode": record.tls_mode} | detail)
