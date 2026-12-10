"""One sign-in for the Admin and for staff, and what staff may do."""

from service_kit.auth.service import Authenticator, EnvAdminAuthenticator
from service_kit.permissions import Actor

# Permission names, the same strings as the staff learning module's own.
STAFF_ALLOWED = frozenset({"view_dashboard", "use_learning", "use_academy"})


class StaffAdminAuthenticator:
    """The Admin from the environment, or an enabled staff member; a session says which it is."""

    def __init__(self, admin: EnvAdminAuthenticator, staff: Authenticator) -> None:
        self._admin, self._staff = admin, staff

    async def verify(self, username: str, password: str) -> Actor | None:
        if actor := await self._admin.verify(username, password):
            return actor
        found = await self._staff.verify(username, password)
        return Actor(found.name, session_id=found.session_id, staff=True, label=found.label) if found else None

    async def actor_for(self, session_id: str | None) -> Actor | None:
        if actor := await self._admin.actor_for(session_id):
            return actor
        found = await self._staff.actor_for(session_id)  # re-checked here on every request
        return Actor(found.name, session_id=found.session_id, staff=True, label=found.label) if found else None

    async def known_name(self, username: str) -> str:
        known = await self._admin.known_name(username)
        return known if known != "unknown" else await self._staff.known_name(username)


class RoleChecker:
    """The Admin may do anything; staff only what is listed; anyone else nothing."""

    def __init__(self, staff_allowed: frozenset[str]) -> None:
        self._staff_allowed = staff_allowed

    def allows(self, actor: Actor | None, permission: str, target: str) -> bool:
        if actor is None:
            return False
        if actor.is_admin:
            return True
        return actor.staff and permission in self._staff_allowed


def staff_checker() -> RoleChecker:
    return RoleChecker(STAFF_ALLOWED)
