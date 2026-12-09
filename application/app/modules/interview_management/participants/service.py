"""Participant accounts, which only the Admin creates and changes."""

from __future__ import annotations

import asyncio
import re

from ai_kit.errors import Rejected
from service_kit.audit.service import AuditService
from service_kit.columns import new_id
from service_kit.errors import AppError, ErrorCode
from sqlalchemy.exc import IntegrityError

from app.module import PeopleDirectory
from app.modules.interview_management.models import Participant
from app.modules.interview_management.participants.passwords import generate_password, hash_password
from app.modules.interview_management.repository import Repository

KINDS = ("staff", "candidate")
MIN_PASSWORD = 8
USERNAME = r"[a-z0-9._@-]{3,64}"
TAKEN = "That username is taken."


def normalise_username(text: str) -> str:
    return text.strip().casefold()


def _details(data: dict[str, str], errors: dict[str, str]) -> dict[str, str]:
    name, kind = str(data.get("name", "")).strip(), str(data.get("kind", ""))
    if not name:
        errors["name"] = "Enter the name."
    if kind not in KINDS:
        errors["kind"] = "Choose Staff or Candidate."
    return {"name": name, "kind": kind}


def _password(data: dict[str, str], errors: dict[str, str]) -> str:
    """The typed password, or a new one when left blank."""
    typed = str(data.get("password", ""))
    if not typed.strip():
        return generate_password()
    if len(typed) < MIN_PASSWORD:
        errors["password"] = f"Use at least {MIN_PASSWORD} characters."
    return typed


class ParticipantService:
    def __init__(self, repository: Repository, audit: AuditService, admin_username: str,
                 people: PeopleDirectory | None = None) -> None:
        self._repository, self._audit, self._people = repository, audit, people
        self._admin = normalise_username(admin_username)

    async def list(self) -> list[Participant]:
        return sorted(await self._repository.find(Participant), key=lambda p: (p.name.casefold(), p.username))

    async def get(self, participant_id: str) -> Participant:
        found = await self._repository.get(Participant, participant_id)
        if found is None:
            raise AppError(ErrorCode.NOT_FOUND, "That participant no longer exists", 404)
        return found

    async def create(self, actor: str, data: dict[str, str]) -> tuple[Participant, str]:
        """The new account, and its password to show this once."""
        errors: dict[str, str] = {}
        values = _details(data, errors)
        username = normalise_username(str(data.get("username", "")))
        if not re.fullmatch(USERNAME, username):
            errors["username"] = "Use 3 to 64 letters, digits, dots, dashes, underscores or @."
        elif username == self._admin or await self._repository.find(Participant, Participant.username == username):
            errors["username"] = TAKEN
        password = _password(data, errors)
        if errors:
            raise Rejected(errors=errors)
        row = Participant(username=username, password_hash=await asyncio.to_thread(hash_password, password), **values)
        try:
            await self._repository.add(row)
        except IntegrityError:
            raise Rejected(errors={"username": TAKEN}) from None
        if self._people:  # the person is on the People list too, so a CV with the same email joins them
            await self._people.ensure(row.name, row.username)
        await self._log(actor, "create", row)
        return row, password

    async def update(self, actor: str, participant_id: str, data: dict[str, str]) -> None:
        row = await self.get(participant_id)
        errors: dict[str, str] = {}
        values = _details(data, errors)
        if errors:
            raise Rejected(errors=errors)
        # A change of kind must never revive a session from before it.
        stamp = {"session_stamp": new_id()} if values["kind"] != row.kind else {}
        await self._repository.change(Participant, row.id, **values, **stamp)
        await self._log(actor, "update", row)

    async def reset_password(self, actor: str, participant_id: str, data: dict[str, str]) -> str:
        row = await self.get(participant_id)
        errors: dict[str, str] = {}
        password = _password(data, errors)
        if errors:
            raise Rejected(errors=errors)
        await self._repository.change(
            Participant, row.id, password_hash=await asyncio.to_thread(hash_password, password),
            session_stamp=new_id())
        await self._log(actor, "password", row)
        return password

    async def set_enabled(self, actor: str, participant_id: str, enabled: bool) -> None:
        row = await self.get(participant_id)
        if row.enabled == enabled:
            return
        await self._repository.change(Participant, row.id, enabled=enabled, session_stamp=new_id())
        await self._log(actor, "enable" if enabled else "disable", row)

    async def delete(self, actor: str, participant_id: str) -> None:
        row = await self.get(participant_id)
        await self._repository.delete_participant(row.id)
        await self._log(actor, "delete", row)

    async def _log(self, actor: str, action: str, row: Participant) -> None:
        await self._audit.record(actor, f"participant.{action}", row.username, "success", {"participant_id": row.id})
