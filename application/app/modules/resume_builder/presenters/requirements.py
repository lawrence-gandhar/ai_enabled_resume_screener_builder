"""Requirements as tables and form fields."""

from service_kit.web import when
from ui_kit import Action, Actions, Column, Field, Stacked, Table

from app.modules.resume_builder.models import Requirement


def _summary(items: list[str], shown: int = 3) -> str:
    text = ", ".join(item[:60] for item in items[:shown])
    return f"{text} and {len(items) - shown} more" if len(items) > shown else text


def requirements_table(requirements: list[Requirement]) -> Table:
    rows = [{
        "title": Stacked(r.title, r.description[:120]),
        "must": _summary(r.must_have),
        "pass": f"{r.pass_score} / 10",
        "added": when(r.created_at),
        "actions": Actions([Action("Matches", "la-search", href=f"/requirements/{r.id}/matches"),
                            Action("Edit", "la-pen", get=f"/requirements/{r.id}/edit")]),
    } for r in requirements]
    columns = [Column("title", "Requirement"), Column("must", "Must have"), Column("pass", "Pass score"),
               Column("added", "Added"),
               Column("actions", "")]
    return Table("requirements-table", columns, rows, "No requirements match your search.")


def requirement_fields(values: dict, errors: dict) -> list[Field]:
    def field(name: str, label: str, kind: str = "text", **extra) -> Field:
        return Field(name, label, kind, str(values.get(name) or ""), error=errors.get(name, ""), **extra)

    return [
        field("title", "Title", placeholder="Backend developer"),
        field("description", "Description", "textarea", help="What the person will do."),
        field("must_have", "Must have", "textarea", help="One skill or requirement per line.",
              placeholder="Python\nREST APIs"),
        field("nice_to_have", "Nice to have", "textarea", help="One per line. Counts for less.",
              placeholder="Docker"),
        field("min_years", "Minimum years of experience", placeholder="Optional"),
        field("pass_score", "Pass score", placeholder="7",
              help="People scoring at least this, from 1 to 10, meet the requirement."),
    ]


def requirement_values(requirement: Requirement) -> dict:
    return {"title": requirement.title, "description": requirement.description,
            "must_have": "\n".join(requirement.must_have), "nice_to_have": "\n".join(requirement.nice_to_have),
            "min_years": "" if requirement.min_years is None else requirement.min_years,
            "pass_score": requirement.pass_score}
