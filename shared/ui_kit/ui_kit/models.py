"""Typed data that pages inject into components."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Column:
    key: str
    label: str


@dataclass(frozen=True)
class Table:
    id: str
    columns: Sequence[Column]
    rows: Sequence[Mapping[str, object]] = field(default_factory=list)
    empty_message: str = "No records"


@dataclass(frozen=True)
class Tile:
    label: str
    value: str
    icon: str = "la-cube"
    tone: str = "neutral"  # neutral, success, danger


@dataclass(frozen=True)
class NavItem:
    label: str
    href: str
    icon: str
    active: bool = False


@dataclass(frozen=True)
class Page:
    current: int
    total: int
    base_url: str


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    type: str = "text"
    value: str = ""
    required: bool = False
    autocomplete: str = "off"
