"""What a module gives the application. Modules know this contract, not each other."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Protocol

from litestar import Request
from service_kit.auth.service import Authenticator
from service_kit.permissions import PermissionChecker
from ui_kit import Table, Tile


# Runs one queued job for the saved item with this ID.
JobHandler = Callable[[str], Awaitable[None]]


@dataclass(frozen=True)
class RequirementInfo:
    """A requirement as modules other than its owner see it."""

    id: str
    title: str
    description: str
    must_have: tuple[str, ...]
    nice_to_have: tuple[str, ...]
    pass_score: int


class RequirementDirectory(Protocol):
    async def list(self) -> list[RequirementInfo]:
        """All requirements, newest first."""

    async def find(self, requirement_id: str) -> RequirementInfo | None: ...


@dataclass(frozen=True)
class Panel:
    """A table the module wants shown on the dashboard."""

    title: str
    table: Table
    link_label: str = ""
    link_href: str = ""


@dataclass(frozen=True)
class DashboardSection:
    title: str
    tiles: list[Tile]
    panels: list[Panel] = field(default_factory=list)
    services: list[dict] = field(default_factory=list)  # rows: name, status, detail


@dataclass(frozen=True)
class Module:
    name: str
    navigation: tuple[tuple[str, str, str], ...]  # label, address, icon
    audit_actions: dict[str, str]
    handlers: list
    state: dict
    dashboard: Callable[[Request], Awaitable[DashboardSection]]
    templates: object  # folder
    jobs: dict[str, JobHandler] = field(default_factory=dict)  # by kind, unique across modules
    requirements: RequirementDirectory | None = None  # set by the module that owns requirements


@dataclass(frozen=True)
class PortalPart:
    """What a module gives the test portal: its pages and who may sign in to them."""

    handlers: list
    authenticator: Authenticator
    permissions: PermissionChecker
    state: dict
    templates: object  # folder
