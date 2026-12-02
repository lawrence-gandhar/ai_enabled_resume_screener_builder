"""Requirements and the documents behind them as data for the shared components."""

from collections.abc import Callable

from service_kit.web import when
from ui_kit import Action, Actions, Column, PickList, PickRow, Stacked, Table

from app.module import RequirementInfo
from app.modules.interview_management.models import Document
from app.modules.interview_management.presenters.documents import status
from app.modules.interview_management.presenters.setup import state

PATH = "/interview/requirements"


def requirements_table(requirements: list[RequirementInfo], linked: dict[str, set[str]], ready: set[str],
                       approved: dict[str, int], assigned: dict[str, int], tests: dict[str, str],
                       empty: str) -> Table:
    rows = [{
        "title": Stacked(r.title, r.description[:120]),
        "documents": len(linked.get(r.id, ())),
        "ready": len(linked.get(r.id, set()) & ready),
        "approved": approved.get(r.id, 0),
        "participants": assigned.get(r.id, 0),
        "test": state(tests.get(r.id) == "open"),
        "actions": Actions([Action("Choose documents", "la-tasks", href=f"{PATH}/{r.id}"),
                            Action("Questions", "la-question-circle", href=f"{PATH}/{r.id}/questions"),
                            Action("Participants", "la-user-graduate", href=f"{PATH}/{r.id}/participants"),
                            Action("Set up test", "la-stopwatch", href=f"{PATH}/{r.id}/test")]),
    } for r in requirements]
    columns = [Column("title", "Requirement"), Column("documents", "Documents"), Column("ready", "Ready"),
               Column("approved", "Approved questions"), Column("participants", "Participants"), Column("test", "Test"),
               Column("actions", "")]
    return Table("interviews-table", columns, rows, empty)


def choose_documents(requirement_id: str, documents: list[Document], linked: set[str],
                     needs_vectors: Callable[[Document], bool], empty: str) -> PickList:
    rows = [PickRow(d.id, d.filename, f"Uploaded {when(d.created_at)}", [status(d, needs_vectors(d))],
                    checked=d.id in linked) for d in documents]
    return PickList("choose-documents", f"{PATH}/{requirement_id}/documents", rows, "Save links", empty,
                    hidden=[("shown", d.id) for d in documents])


def choose_requirements(document_id: str, requirements: list[RequirementInfo], linked: set[str],
                        empty: str) -> PickList:
    rows = [PickRow(r.id, r.title, r.description[:120], checked=r.id in linked) for r in requirements]
    return PickList("choose-requirements", f"/interview/documents/{document_id}/requirements", rows, "Save links",
                    empty, hidden=[("shown", r.id) for r in requirements])
