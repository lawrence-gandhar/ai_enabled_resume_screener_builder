"""The Admin's learning pages as data for the shared components."""

from service_kit.web import when
from ui_kit import Action, Actions, Column, PickList, PickRow, ProgressCard, Table, Tile

from app.module import AttemptView, StudyDocument
from app.modules.staff_learning.presenters.dashboard import rating
from app.modules.staff_learning.presenters.tests import STATES
from app.modules.staff_learning.progress.service import Growth, RequirementProgress, Summary

MATERIALS, STAFF = "/learning/materials", "/learning/staff"


def change(tenths: int | None) -> str:
    return "—" if tenths is None else f"{tenths / 10:+.1f}"


def materials_list(documents: list[StudyDocument], shown: set[str]) -> PickList:
    rows = [PickRow(d.id, d.name, checked=d.id in shown) for d in documents]
    return PickList("materials-list", MATERIALS, rows, "Save visible documents",
                    "No documents are linked to a test yet.")


def staff_table(rows: list[tuple[str, str, Summary, Growth]]) -> Table:
    columns = [Column("name", "Name"), Column("taken", "Tests taken"), Column("passed", "Passed"),
               Column("average", "Average"), Column("best", "Best"), Column("growth", "Growth"),
               Column("actions", "")]
    return Table("staff-table", columns, [{
        "name": name, "taken": summary.tests_taken, "passed": summary.passed, "average": rating(summary.average_tenths),
        "best": rating(summary.best_tenths), "growth": change(growth.change_tenths),
        "actions": Actions([Action("Open", "la-eye", href=f"{STAFF}/{pid}")]),
    } for pid, name, summary, growth in rows], "No staff members yet.")


def growth_tiles(growth: Growth) -> list[Tile]:
    return [Tile("First rating", rating(growth.first_tenths), "la-flag"),
            Tile("Latest rating", rating(growth.latest_tenths), "la-chart-line"),
            Tile("Change", change(growth.change_tenths), "la-arrow-up")]


def monthly_table(growth: Growth) -> Table:
    return Table("growth-table", [Column("month", "Month"), Column("average", "Average rating")],
                 [{"month": month, "average": rating(tenths)} for month, tenths in growth.monthly],
                 "No finished tests yet.")


def cards(progress: list[RequirementProgress], href: str) -> list[ProgressCard]:
    return [ProgressCard(p.title, p.attempts, rating(p.latest.rating_tenths), rating(p.best.rating_tenths),
                         [tenths for _, tenths in p.trend], href) for p in progress]


def attempts_table(attempts: list[AttemptView]) -> Table:
    columns = [Column("test", "Test"), Column("attempt", "Attempt"), Column("state", "State"),
               Column("marks", "Marks"), Column("rating", "Rating"), Column("when", "Finished")]
    ordered = sorted((a for a in attempts if a.status != "open"), key=lambda a: a.submitted_at or a.started_at,
                     reverse=True)
    return Table("attempts-table", columns, [{
        "test": a.title, "attempt": a.number, "state": STATES.get(a.status, a.status), "marks": f"{a.marks} of {a.total}",
        "rating": rating(a.rating_tenths), "when": when(a.submitted_at or a.started_at)} for a in ordered],
        "No finished tests yet.")
