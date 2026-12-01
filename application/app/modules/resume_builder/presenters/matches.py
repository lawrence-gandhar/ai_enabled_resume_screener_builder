"""Ratings as data for the shared components."""

from ui_kit import Action, Actions, Badge, Badges, Column, PickList, PickRow, Stacked, Table

from app.modules.resume_builder.matching.models import Rating
from app.modules.resume_builder.matching.service import Fit, Fits, Unfinished
from app.modules.resume_builder.matching.suggestions import Suggestion
from app.modules.resume_builder.models import Requirement, Resume


def _score(rating: Rating) -> str:
    return f"{rating.score} / 10" + (" (provisional)" if rating.unchecked else "")


def fit_badges(fits: Fits, person_id: str, resume_id: str | None = None) -> Badges:
    """The requirements a person, or one of their CVs, reaches the pass score for."""
    found: list[Fit] = fits.of(person_id, resume_id)
    items = [Badge(f"{f.requirement.title} · {f.score}/10" + (" (provisional)" if f.unchecked else ""), "success")
             for f in found[:FITS_SHOWN]]
    if len(found) > FITS_SHOWN:
        items.append(Badge(f"+{len(found) - FITS_SHOWN} more", href=f"/people/{person_id}"))
    return Badges(items, "Fits none yet" if person_id in fits.rated else "Not rated yet")


PAIR_STATUS = {"queued": Badge("Queued", "warning"), "processing": Badge("Rating", "warning"),
               "failed": Badge("Failed", "danger"), "ready": Badge("Not fully rated")}


FITS_SHOWN = 5


def suggestion_rows(suggestions: list[Suggestion]) -> list[PickRow]:
    def asked(count: int) -> str:
        return f"{count} criteria to ask" if count != 1 else "1 criterion to ask"

    return [PickRow(s.value, s.title, f"{s.detail} · {asked(s.to_ask) if s.to_ask else 'nothing to ask'}",
                    [Badge(text, "success") for text in s.met]) for s in suggestions]


def choose_cvs(requirement_id: str, suggestions: list[Suggestion]) -> PickList:
    return PickList("choose-cvs", f"/requirements/{requirement_id}/rate", suggestion_rows(suggestions),
                    "Rate selected", "No analyzed CVs to choose. Upload and analyze them on People.")


def choose_requirements(person_id: str, resume_id: str, suggestions: list[Suggestion]) -> PickList:
    return PickList("choose-requirements", f"/people/{person_id}/cv/{resume_id}/choose",
                    suggestion_rows(suggestions), "Rate selected",
                    "No requirements to choose. Add one on Requirements.")


def unfinished_table(requirement_id: str, pairs: list[Unfinished]) -> Table:
    base = f"/requirements/{requirement_id}"

    def actions(pair: Unfinished) -> Actions:
        found = [] if pair.status in ("queued", "processing") else [
            Action("Rate again", "la-redo", post=f"{base}/rate", target="#results-region",
                   values={"ids": pair.resume_id})]
        return Actions([*found, Action("Remove", "la-times", post=f"{base}/remove/{pair.resume_id}",
                                       target="#results-region")])

    rows = [{"cv": Stacked(p.person_name, p.filename), "status": PAIR_STATUS[p.status], "reason": p.failure,
             "actions": actions(p)} for p in pairs]
    columns = [Column("cv", "CV"), Column("status", "Status"), Column("reason", "Reason"), Column("actions", "")]
    return Table("unfinished-pairs", columns, rows)


def _fit(requirement: Requirement, rating: Rating) -> Badge:
    return Badge("Fits", "success") if rating.score >= requirement.pass_score else Badge("Below pass score")


def fits_first(entries: list[tuple[Requirement, list[Rating]]]) -> list[tuple[Requirement, list[Rating]]]:
    """Requirements the person reaches the pass score for, before the rest; otherwise as given."""
    def fits(entry) -> bool:
        requirement, ratings = entry
        return any(r.resume_id is None and r.score >= requirement.pass_score for r in ratings)

    return sorted(entries, key=lambda entry: not fits(entry))


def person_ratings_table(entries: list[tuple[Requirement, list[Rating]]], resumes: list[Resume]) -> Table:
    """One row per requirement: the combined score and each CV's, newest CV first."""
    rows = []
    for requirement, ratings in entries:
        by_cv = {rating.resume_id: rating for rating in ratings}
        rows.append({
            "requirement": requirement.title,
            "combined": _score(by_cv[None]) if None in by_cv else "",
            "fit": _fit(requirement, by_cv[None]) if None in by_cv else "",
            "cvs": ", ".join(f"{r.filename}: {_score(by_cv[r.id])}" for r in resumes if r.id in by_cv),
            "actions": Actions([Action("Open results", "la-search", href=f"/requirements/{requirement.id}/matches")]),
        })
    columns = [Column("requirement", "Requirement"), Column("combined", "Combined"), Column("fit", "Fit"),
               Column("cvs", "CVs"),
               Column("actions", "")]
    return Table("person-ratings", columns, rows, "Not rated yet.")
