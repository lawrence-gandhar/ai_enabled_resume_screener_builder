"""The Resources page as plain rows for its templates."""

from dataclasses import dataclass

from service_kit.web import when
from ui_kit import Field

from app.modules.academy.models import Resource

PATH = "/academy/resources"
KINDS = {"file": "PDF", "link": "Link"}
NOTICES = {"added": "Resource added.", "updated": "Resource saved.", "deleted": "Resource deleted."}


@dataclass(frozen=True)
class Row:
    title: str
    kind: str
    description: str
    author: str
    shared: str
    added: str
    edit: str
    delete: str
    open: str  # the address a link opens, or empty
    download: str  # the download address of a file, or empty
    rating: str = ""


def row(resource: Resource, author: str = "", rating: str = "") -> Row:
    base = f"{PATH}/{resource.id}"
    return Row(resource.title, KINDS[resource.kind], resource.description, author, "Yes" if resource.shared else "No",
               when(resource.created_at), f"{base}/edit", f"{base}/delete",
               resource.url if resource.kind == "link" else "", f"{base}/download" if resource.kind == "file" else "", rating)


def mine(resources: list[Resource], ratings: dict) -> list[Row]:
    return [row(r, rating=ratings[r.id].text) for r in resources]


def shared(resources: list[Resource], names: dict[str, str]) -> list[Row]:
    return [row(r, names.get(r.owner_id, "Former staff member")) for r in resources]


def file_fields(values: dict) -> list[Field]:
    return [Field("title", "Title", "text", str(values.get("title", "")), required=True),
            Field("description", "Description", "textarea", str(values.get("description", "")))]


def link_fields(values: dict) -> list[Field]:
    return [*file_fields(values),
            Field("url", "Address", "url", str(values.get("url", "")), required=True, placeholder="https://")]
