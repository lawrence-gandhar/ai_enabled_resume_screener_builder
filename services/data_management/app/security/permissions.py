"""The one permission interface. Auth will replace AdminOnlyChecker later."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class Permission(StrEnum):
    MANAGE_CONNECTIONS = "manage_connections"
    MANAGE_QUERIES = "manage_selections_and_queries"
    RUN_PIPELINES = "run_pipelines"
    READ_RESULTS = "read_results"
    VIEW_AUDIT = "view_audit"


@dataclass(frozen=True)
class Actor:
    name: str
    is_admin: bool = False


class PermissionChecker(Protocol):
    def allows(self, actor: Actor | None, permission: Permission, target: str) -> bool: ...


class AdminOnlyChecker:
    def allows(self, actor: Actor | None, permission: Permission, target: str) -> bool:
        return actor is not None and actor.is_admin
