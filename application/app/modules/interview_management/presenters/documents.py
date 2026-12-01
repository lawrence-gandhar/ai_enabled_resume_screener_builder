"""Documents as data for the shared components."""

from collections.abc import Callable

from service_kit.web import when
from ui_kit import Action, Actions, Badge, Badges, Column, PickList, PickRow, Stacked, Table

from app.module import RequirementInfo
from app.modules.interview_management.errors import message
from app.modules.interview_management.models import Document

NOT_VECTORIZED = Badge("Not vectorized", "neutral")
STATUSES = {"new": NOT_VECTORIZED, "queued": Badge("Queued", "warning"),
            "processing": Badge("Processing", "warning"), "ready": Badge("Ready", "success"),
            "failed": Badge("Failed", "danger")}
REGION = "#documents-region"


def status(document: Document, needs_vectors: bool) -> Badge:
    """A ready document made with an earlier embedding model counts as not vectorized."""
    if document.status == "ready" and needs_vectors:
        return NOT_VECTORIZED
    return STATUSES[document.status]


def _reason(document: Document) -> str:
    return message(document.error_code) if document.status == "failed" else ""


def pending_list(documents: list[Document], needs_vectors: Callable[[Document], bool]) -> PickList:
    """Documents waiting for someone to press Vectorize, failed ones included."""
    rows = [PickRow(d.id, d.filename, _reason(d) or f"Uploaded {when(d.created_at)}", [status(d, True)])
            for d in documents if needs_vectors(d)]
    return PickList("pending-documents", "/interview/documents/vectorize", rows, "Vectorize selected",
                    all_button="Vectorize all", target=REGION)


def documents_table(documents: list[Document], needs_vectors: Callable[[Document], bool],
                    links: dict[str, list[RequirementInfo]], back: dict[str, str],
                    empty: str = "No documents match your search.") -> Table:
    rows = [{
        "file": Stacked(d.filename, _reason(d)),
        "requirements": Badges([Badge(r.title) for r in links.get(d.id, [])], "None"),
        "status": status(d, needs_vectors(d)),
        "added": when(d.created_at),
        "actions": Actions([
            Action("Choose requirements", "la-tasks", href=f"/interview/documents/{d.id}/requirements"),
            Action("Delete document", "la-trash", post=f"/interview/documents/{d.id}/delete", target=REGION,
                   values=back, confirm=f"Delete {d.filename}? Its links to requirements are removed too.")]),
    } for d in documents]
    columns = [Column("file", "File"), Column("requirements", "Requirements"), Column("status", "Status"),
               Column("added", "Uploaded"), Column("actions", "")]
    return Table("documents-table", columns, rows, empty)
