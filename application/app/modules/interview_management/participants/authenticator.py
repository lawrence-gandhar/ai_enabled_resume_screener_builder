"""Who may sign in to the test portal: enabled participants, and nobody else."""

import asyncio

from service_kit.permissions import Actor

from app.modules.interview_management.models import Participant
from app.modules.interview_management.permissions import Permission
from app.modules.interview_management.participants.passwords import generate_password, hash_password, password_matches
from app.modules.interview_management.participants.service import normalise_username
from app.modules.interview_management.repository import Repository

# Checked when there is no such user, so the reply takes as long.
_NOBODY = hash_password(generate_password())


def _actor(row: Participant) -> Actor:
    return Actor(row.username, session_id=row.session_stamp, label=row.name)


class ParticipantAuthenticator:
    def __init__(self, repository: Repository) -> None:
        self._repository = repository

    async def verify(self, username: str, password: str) -> Actor | None:
        row = await self._by_username(username)
        matches = await asyncio.to_thread(password_matches, password, row.password_hash if row else _NOBODY)
        return _actor(row) if row and row.enabled and matches else None

    async def actor_for(self, session_id: str | None) -> Actor | None:
        row = await self.account(session_id)
        return _actor(row) if row else None

    async def account(self, session_id: str | None) -> Participant | None:
        if not session_id:
            return None
        found = await self._repository.find(
            Participant, Participant.session_stamp == session_id, Participant.enabled.is_(True))
        return found[0] if found else None

    async def known_name(self, username: str) -> str:
        row = await self._by_username(username)
        return row.username if row else "unknown"

    async def _by_username(self, username: str) -> Participant | None:
        found = await self._repository.find(Participant, Participant.username == normalise_username(username))
        return found[0] if found else None


class ParticipantChecker:
    """A signed-in participant may take tests and nothing else."""

    def allows(self, actor: Actor | None, permission: str, target: str) -> bool:
        return actor is not None and not actor.is_admin and permission == Permission.TAKE_TESTS
