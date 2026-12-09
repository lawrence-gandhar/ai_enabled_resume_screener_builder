"""The one permission interface. Auth will replace AdminOnlyChecker later."""

from dataclasses import dataclass
from typing import Protocol

# Shared by every service; each service defines the rest of its own permissions.
VIEW_AUDIT = "view_audit"


@dataclass(frozen=True)
class Actor:
    name: str
    is_admin: bool = False
    session_id: str = ""  # what the session keeps; empty means the name
    staff: bool = False  # signed in as staff: drives the menu only, the checker decides access
    label: str = ""  # the person's own name, shown in the page header; empty means the name

    @property
    def display(self) -> str:
        return self.label or self.name


class PermissionChecker(Protocol):
    def allows(self, actor: Actor | None, permission: str, target: str) -> bool: ...


class AdminOnlyChecker:
    def allows(self, actor: Actor | None, permission: str, target: str) -> bool:
        return actor is not None and actor.is_admin
