"""The Category Management pages as data for the shared components."""

from ui_kit import Action, Actions, Badge, Column, Field, Table

from app.modules.academy.categories.admin import CategoryNode
from app.modules.academy.presenters.admin import BASE

PATH = f"{BASE}/categories"
TABLE = "categories-table"
NOTICES = {"added": "Category added.", "renamed": "Category renamed.", "moved": "Category moved.",
           "activated": "Category activated.", "deactivated": "Category deactivated."}
DIRECTIONS = ("up", "down")
SWITCHES = {"1": True, "0": False}
CHILD = "— "  # shown before the name of a sub-category
PARENT_CODES = ("bad_parent", "parent_has_courses")


def _state(node: CategoryNode) -> Badge:
    if not node.category.active:
        return Badge("Inactive")
    if not node.parent_active:
        return Badge("Inactive (parent)")
    return Badge("Active", "success")


def _actions(node: CategoryNode) -> Actions:
    base = f"{PATH}/{node.category.id}"
    items = [Action("Open", "la-pen", href=base)]
    for shown, label, icon, direction in ((node.can_move_up, "Move up", "la-arrow-up", "up"),
                                          (node.can_move_down, "Move down", "la-arrow-down", "down")):
        if shown:
            items.append(Action(label, icon, post=f"{base}/move", target=f"#{TABLE}", values={"direction": direction}))
    active = node.category.active
    items.append(Action("Deactivate" if active else "Activate", "la-toggle-off" if active else "la-toggle-on",
                        post=f"{base}/active", target=f"#{TABLE}", values={"active": "0" if active else "1"}))
    return Actions(items)


def categories_table(nodes: list[CategoryNode]) -> Table:
    columns = [Column("name", "Name"), Column("state", "State"), Column("courses", "Courses"), Column("actions", "")]
    rows = [{"name": (CHILD if node.depth else "") + node.category.name, "state": _state(node),
             "courses": node.courses, "actions": _actions(node)} for node in nodes]
    return Table(TABLE, columns, rows, "No categories have been added yet.")


def add_fields(nodes: list[CategoryNode], name: str = "", parent_id: str = "", code: str = "", text: str = "") -> list[Field]:
    """The add form; a refusal's text sits on the field it is about."""
    parents = [("", "Top level")] + [(node.category.id, node.category.name) for node in nodes if node.depth == 0]
    about_parent = code in PARENT_CODES
    return [Field("name", "Name", value=name, required=True, error="" if about_parent else text),
            Field("parent_id", "Parent", "select", parent_id, options=parents, error=text if about_parent else "")]


def name_fields(name: str, text: str = "") -> list[Field]:
    return [Field("name", "Name", value=name, required=True, error=text)]
