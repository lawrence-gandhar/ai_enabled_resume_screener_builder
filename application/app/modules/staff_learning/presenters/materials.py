"""Study documents per requirement."""

from dataclasses import dataclass

from ui_kit import Action, Actions, Column, Table

from app.module import StudyDocument


@dataclass(frozen=True)
class Shelf:
    title: str
    table: Table


def shelf(title: str, key: str, documents: list[StudyDocument]) -> Shelf:
    columns = [Column("name", "Document"), Column("actions", "")]
    return Shelf(title, Table(f"materials-{key}", columns, [{
        "name": d.name, "actions": Actions([Action("Download", "la-download", href=f"/staff/materials/{d.id}")]),
    } for d in documents]))
