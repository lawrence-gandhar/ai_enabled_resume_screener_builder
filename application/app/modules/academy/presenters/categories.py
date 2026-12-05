"""The Category Management page as plain rows for its template."""

from dataclasses import dataclass

from ui_kit import Field

from app.modules.academy.categories.admin import CategoryNode
from app.modules.academy.presenters.admin import BASE

PATH = f"{BASE}/categories"
NOTICES = {"added": "Category added.", "renamed": "Category renamed.", "moved": "Category moved.",
           "activated": "Category activated.", "deactivated": "Category deactivated."}
DIRECTIONS = ("up", "down")
SWITCHES = {"1": True, "0": False}


@dataclass(frozen=True)
class Row:
    name: str
    nested: bool
    state: dict
    courses: int
    base: str
    can_move_up: bool
    can_move_down: bool
    toggle_value: str
    toggle_label: str
    toggle_icon: str


def _state(node: CategoryNode) -> dict:
    if not node.category.active:
        return {"label": "Inactive", "tone": "neutral"}
    if not node.parent_active:
        return {"label": "Inactive (parent)", "tone": "neutral"}
    return {"label": "Active", "tone": "success"}


def rows(nodes: list[CategoryNode]) -> list[Row]:
    return [Row(node.category.name, node.depth > 0, _state(node), node.courses, f"{PATH}/{node.category.id}",
                node.can_move_up, node.can_move_down,
                "0" if node.category.active else "1", "Deactivate" if node.category.active else "Activate",
                "la-toggle-off" if node.category.active else "la-toggle-on") for node in nodes]


def add_fields(nodes: list[CategoryNode], name: str = "", parent_id: str = "") -> list[Field]:
    parents = [("", "Top level")] + [(node.category.id, node.category.name) for node in nodes if node.depth == 0]
    return [Field("name", "Name", value=name, required=True),
            Field("parent_id", "Parent", "select", parent_id, options=parents)]
