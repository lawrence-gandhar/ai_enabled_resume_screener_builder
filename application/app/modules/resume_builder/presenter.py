"""Turns the module's records into data for the shared components."""

from service_kit.web import when
from ui_kit import Action, Actions, Badge, Column, Field, Stacked, Table

from app.modules.resume_builder.errors import message
from app.modules.resume_builder.jobs import is_busy
from app.modules.resume_builder.models import Requirement, Resume

STATUSES = {"queued": Badge("Queued", "warning"), "processing": Badge("Processing", "warning"),
            "ready": Badge("Ready", "success"), "failed": Badge("Failed", "danger")}


def resumes_table(resumes: list[Resume], empty: str = "No resumes match your search.") -> Table:
    rows = []
    for resume in resumes:
        base = f"/resumes/{resume.id}"
        actions = [Action("Edit candidate", "la-pen", get=f"{base}/edit")]
        if resume.status != "ready" and not is_busy(resume):
            actions.append(Action("Try again", "la-redo", post=f"{base}/retry", target="#resumes-region"))
        actions.append(Action("Delete resume", "la-trash", post=f"{base}/delete", target="#resumes-region",
                              confirm=f"Delete {resume.filename}, its matches and CVs? This cannot be undone."))
        detail = message(resume.error_code) if resume.status == "failed" else resume.candidate_email
        rows.append({
            "name": Stacked(resume.candidate_name or "Name not read yet", resume.filename),
            "detail": detail, "status": STATUSES[resume.status], "added": when(resume.created_at),
            "actions": Actions(actions),
        })
    columns = [Column("name", "Candidate"), Column("detail", "Details"), Column("status", "Status"),
               Column("added", "Uploaded"), Column("actions", "")]
    return Table("resumes-table", columns, rows, empty)


def _summary(items: list[str], shown: int = 3) -> str:
    text = ", ".join(item[:60] for item in items[:shown])
    return f"{text} and {len(items) - shown} more" if len(items) > shown else text


def requirements_table(requirements: list[Requirement]) -> Table:
    rows = [{
        "title": Stacked(r.title, r.description[:120]),
        "must": _summary(r.must_have),
        "added": when(r.created_at),
        "actions": Actions([Action("Find matches", "la-search", href=f"/requirements/{r.id}/matches"),
                            Action("Edit", "la-pen", get=f"/requirements/{r.id}/edit")]),
    } for r in requirements]
    columns = [Column("title", "Requirement"), Column("must", "Must have"), Column("added", "Added"),
               Column("actions", "")]
    return Table("requirements-table", columns, rows)


def candidate_fields(resume: Resume, values: dict | None = None, errors: dict | None = None) -> list[Field]:
    values = values or {"candidate_name": resume.candidate_name, "candidate_email": resume.candidate_email}
    errors = errors or {}
    return [Field(name, label, value=values.get(name, ""), error=errors.get(name, ""))
            for name, label in (("candidate_name", "Candidate name"), ("candidate_email", "Email"))]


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
    ]


def requirement_values(requirement: Requirement) -> dict:
    return {"title": requirement.title, "description": requirement.description,
            "must_have": "\n".join(requirement.must_have), "nice_to_have": "\n".join(requirement.nice_to_have),
            "min_years": "" if requirement.min_years is None else requirement.min_years}
