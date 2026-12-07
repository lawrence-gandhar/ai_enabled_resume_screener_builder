"""The Resources page as plain rows for its templates."""

from service_kit.web import when
from ui_kit import Action, Actions, Badge, Column, Field, Table

from app.modules.academy.models import Resource

PATH = "/academy/resources"
KINDS = {"file": "PDF", "link": "Link"}
MINE, OTHERS = "my-resources-table", "shared-resources-table"
NOTICES = {"added": "Resource added.", "updated": "Resource saved.", "deleted": "Resource deleted."}


def _kind(resource: Resource) -> Badge:
    return Badge(KINDS[resource.kind])


def _actions(resource: Resource, owned: bool) -> Actions:
    base = f"{PATH}/{resource.id}"
    items = [Action("Open", "la-external-link-alt", href=resource.url, new_tab=True) if resource.kind == "link"
             else Action("Download", "la-download", href=f"{base}/download")]
    if owned:
        items += [Action("Edit", "la-pen", href=f"{base}/edit"),
                  Action("Delete", "la-trash", post=f"{base}/delete", target=f"#{MINE}", confirm="Delete this resource?")]
    return Actions(items)


def mine(resources: list[Resource], ratings: dict, empty: str) -> Table:
    columns = [Column("title", "Title"), Column("kind", "Type"), Column("description", "Description"),
               Column("shared", "Shared"), Column("rating", "Rating"), Column("added", "Added"), Column("actions", "")]
    rows = [{"title": r.title, "kind": _kind(r), "description": r.description,
             "shared": Badge("Yes", "success") if r.shared else Badge("No"), "rating": ratings[r.id].text,
             "added": when(r.created_at), "actions": _actions(r, True)} for r in resources]
    return Table(MINE, columns, rows, empty)


def shared(resources: list[Resource], names: dict[str, str]) -> Table:
    columns = [Column("title", "Title"), Column("kind", "Type"), Column("description", "Description"),
               Column("author", "Author"), Column("actions", "")]
    rows = [{"title": r.title, "kind": _kind(r), "description": r.description,
             "author": names.get(r.owner_id, "Former staff member"), "actions": _actions(r, False)} for r in resources]
    return Table(OTHERS, columns, rows, "Nobody has shared a resource yet.")


def _details(values: dict, prefix: str = "") -> list[Field]:
    """Title and description; a prefix keeps the ids apart where two forms share a page."""
    dash = f"{prefix}-" if prefix else ""
    return [Field("title", "Title", "text", str(values.get("title", "")), required=True, id=f"{dash}title"),
            Field("description", "Description", "textarea", str(values.get("description", "")),
                  id=f"{dash}description")]


def _shared(values: dict) -> Field:
    return Field("shared", "Share with other staff", "checkbox", "1", checked=bool(values.get("shared")))


def file_fields(values: dict) -> list[Field]:
    """The fields the edit page shows for a file."""
    return [*_details(values), _shared(values)]


def link_fields(values: dict) -> list[Field]:
    """The fields the edit page shows for a link."""
    return [*_details(values), Field("url", "Address", "url", str(values.get("url", "")), required=True,
                                     placeholder="https://"), _shared(values)]


def add_file_fields(values: dict, hint: str) -> list[Field]:
    return [*_details(values, "file"), Field("file", "PDF file", "file", help=hint, accept="application/pdf,.pdf")]


def add_link_fields(values: dict) -> list[Field]:
    return [*_details(values, "link"), Field("url", "Address", "url", str(values.get("url", "")), required=True,
                                             placeholder="https://", id="link-url")]
