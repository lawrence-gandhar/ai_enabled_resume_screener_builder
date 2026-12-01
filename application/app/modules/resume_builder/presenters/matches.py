"""Ratings as data for the shared components."""

from ui_kit import Action, Actions, Column, Table

from app.modules.resume_builder.matching.models import Rating
from app.modules.resume_builder.models import Requirement, Resume


def _score(rating: Rating) -> str:
    return f"{rating.score} / 10" + (" (provisional)" if rating.unchecked else "")


def person_ratings_table(entries: list[tuple[Requirement, list[Rating]]], resumes: list[Resume]) -> Table:
    """One row per requirement: the combined score and each CV's, newest CV first."""
    rows = []
    for requirement, ratings in entries:
        by_cv = {rating.resume_id: rating for rating in ratings}
        rows.append({
            "requirement": requirement.title,
            "combined": _score(by_cv[None]) if None in by_cv else "",
            "cvs": ", ".join(f"{r.filename}: {_score(by_cv[r.id])}" for r in resumes if r.id in by_cv),
            "actions": Actions([Action("Open results", "la-search", href=f"/requirements/{requirement.id}/matches")]),
        })
    columns = [Column("requirement", "Requirement"), Column("combined", "Combined"), Column("cvs", "CVs"),
               Column("actions", "")]
    return Table("person-ratings", columns, rows, "Not rated yet.")
