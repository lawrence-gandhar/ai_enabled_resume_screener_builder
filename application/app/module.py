"""What a module gives the application. Modules know this contract, not each other."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from litestar import Request
from ui_kit import Table, Tile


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
