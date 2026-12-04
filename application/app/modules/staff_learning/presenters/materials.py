"""Study documents per domain."""

from dataclasses import dataclass

from ui_kit import Action, Actions, Column, Table

from app.module import StudyDocument
from app.modules.staff_learning.domains.service import Domain


@dataclass(frozen=True)
class Shelf:
    title: str
    table: Table


def shelf(domain: Domain, documents: list[StudyDocument]) -> Shelf:
    columns = [Column("name", "Document"), Column("actions", "")]
    return Shelf(domain.name, Table(f"materials-{domain.key.replace(':', '-')}", columns, [{
        "name": d.name, "actions": Actions([Action("Download", "la-download", href=f"/staff/materials/{d.id}")]),
    } for d in documents]))
