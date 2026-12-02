"""A comparison as data for the shared compare matrix."""

from ui_kit import CompareCell, CompareColumn, CompareLine, CompareMatrix

from app.modules.resume_builder.matching.service import CompareCandidate, Comparison


def _facts(candidate: CompareCandidate) -> list[str]:
    facts = [f"Combined {candidate.score} / 10" + (" (provisional)" if candidate.unchecked else ""),
             f"{candidate.met} met"]
    if candidate.unchecked:
        facts.append(f"{candidate.unchecked} not checked")
    return [*facts, f"Best CV: {candidate.best_cv}"]


def compare_matrix(found: Comparison) -> CompareMatrix:
    people = [c.person_id for c in found.candidates]
    return CompareMatrix(
        columns=[CompareColumn(c.name, f"/people/{c.person_id}", _facts(c)) for c in found.candidates],
        lines=[CompareLine(row.criterion, row.kind,
                           [CompareCell(row.cells[pid].verdict, row.cells[pid].quote) for pid in people])
               for row in found.rows],
        only_this=[found.only_this[pid] for pid in people], nobody=found.nobody)
