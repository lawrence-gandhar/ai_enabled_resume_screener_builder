"""People, their profiles and their files as data for the shared components."""

from ai_kit.jobs import is_busy
from service_kit.web import when
from ui_kit import Action, Actions, Badge, Badges, Column, PickList, PickRow, Stacked, Table

from app.modules.resume_builder.errors import message
from app.modules.resume_builder.models import Resume
from app.modules.resume_builder.people.iems import CONFIDENTIAL, SOURCE
from app.modules.resume_builder.people.kinds import KINDS
from app.modules.resume_builder.people.models import Person
from app.modules.resume_builder.people.service import Profile

STATUSES = {"new": Badge("Not analyzed", "neutral"), "queued": Badge("Queued", "warning"),
            "processing": Badge("Processing", "warning"), "ready": Badge("Analyzed", "success"),
            "failed": Badge("Failed", "danger")}
FROM_BA = Badge("From BA", "warning")
FROM_IEMS = Badge("From IEMS", "success")
CONFIDENTIAL_EMPLOYER = Badge("Confidential employer", "warning")


def source_badge(row) -> Badge | None:
    """Where a row that is not from a CV came from."""
    if row.added_by == CONFIDENTIAL:
        return CONFIDENTIAL_EMPLOYER
    if row.added_by.startswith(SOURCE):
        return FROM_IEMS
    return FROM_BA if row.origin == "ba" else None
HIDDEN = Badge("Hidden", "neutral")


def people_table(people: list[Person], skills: dict[str, list[str]], fits: dict[str, Badges],
                 file_counts: dict[str, int],
                 empty: str = "No people match your search.") -> Table:
    rows = [{
        "name": Stacked(person.name, person.headline),
        "email": person.email or Badge("No email", "warning"),
        "skills": Badges([Badge(name) for name in skills.get(person.id, [])], "None listed"),
        "fits": fits[person.id],
        "files": file_counts.get(person.id, 0),
        "actions": Actions([Action("Open profile", "la-eye", href=f"/people/{person.id}")]),
    } for person in people]
    columns = [Column("name", "Name"), Column("email", "Email"), Column("skills", "Skills"),
               Column("fits", "Fits requirements"), Column("files", "CVs"), Column("actions", "")]
    return Table("people-table", columns, rows, empty)


def _delete(resume: Resume, target: str, back: dict) -> Action:
    return Action("Delete CV", "la-trash", post=f"/people/files/{resume.id}/delete", target=target, values=back,
                  confirm=f"Delete {resume.filename}? Details that only this CV states are removed.")


def _file_actions(resume: Resume, target: str, back: dict) -> list[Action]:
    actions = []
    if not resume.is_read and not is_busy(resume):
        values = {"ids": resume.id} | ({"back": back["person_id"]} if "person_id" in back else {})
        actions.append(Action("Analyze", "la-magic", post="/people/analyze", target=target, values=values))
    return [*actions, _delete(resume, target, back)]


def _files(table_id: str, resumes: list[Resume], actions, fits: dict[str, Badges] | None = None) -> Table:
    rows = [{
        "file": Stacked(resume.filename, message(resume.error_code) if resume.status == "failed" else ""),
        "fits": (fits or {}).get(resume.id, ""),
        "status": STATUSES[resume.status], "added": when(resume.created_at),
        "actions": Actions(actions(resume)),
    } for resume in resumes]
    columns = [Column("file", "File"), *([Column("fits", "Fits requirements")] if fits is not None else []),
               Column("status", "Status"), Column("added", "Uploaded"), Column("actions", "")]
    return Table(table_id, columns, rows, "No files.")


def uploads_table(resumes: list[Resume]) -> Table:
    """Files being analyzed."""
    return _files("uploads-table", resumes, lambda r: [_delete(r, "#people-region", {})])


def pending_list(resumes: list[Resume]) -> PickList:
    """Files waiting for someone to press Analyze, failed ones included."""
    rows = [PickRow(r.id, r.filename, message(r.error_code) if r.status == "failed" else f"Uploaded {when(r.created_at)}",
                    [STATUSES[r.status]], Actions([_delete(r, "#people-region", {})])) for r in resumes]
    return PickList("pending-cvs", "/people/analyze", rows, "Analyze selected", all_button="Analyze all",
                    target="#people-region")


def person_files(person: Person, resumes: list[Resume], fits: dict[str, Badges]) -> Table:
    def actions(resume: Resume) -> list[Action]:
        base = f"/people/{person.id}"
        found = [Action("Download", "la-download", href=f"{base}/files/{resume.id}")]
        if resume.is_read:
            found.append(Action("Choose requirements", "la-tasks", href=f"{base}/cv/{resume.id}/choose"))
        back = {"back": "person", "person_id": person.id}
        return [*found, *_file_actions(resume, "#person-region", back)]

    return _files("person-files", resumes, actions, fits)


def contact_rows(person: Person) -> list[dict]:
    values = (("Email", person.email), ("Phone", person.phone), ("Location", person.location),
              ("Links", ", ".join(person.links)), ("Summary", person.summary))
    return [{"primary": label, "secondary": value, "lines": [], "badge": None, "actions": None}
            for label, value in values if value]


def _item(kind: str, row) -> tuple[str, str, list[str]]:
    """A row's main text, quieter text and bullet lines."""
    if kind == "experience":
        dates = " to ".join(v for v in (row.start, row.end) if v)
        return ", ".join(v for v in (row.title, row.employer) if v), dates, row.highlights
    if kind == "education":
        return row.qualification, ", ".join(v for v in (row.institution, row.year) if v), []
    if kind == "certification":
        return row.name, ", ".join(v for v in (row.issuer, row.year) if v), []
    if kind == "project":
        return row.name, ", ".join(row.technologies), [v for v in (row.description, *row.highlights) if v]
    return row.entry, row.heading, []


def skill_badges(profile: Profile) -> Badges:
    """Visible skills, with years where a CV states them."""
    return Badges([Badge(" · ".join(v for v in (row.name, row.years) if v)
                         + (" (From IEMS)" if row.added_by.startswith(SOURCE) else " (From BA)" if row.origin == "ba" else ""),
                         "success" if row.added_by.startswith(SOURCE) else "warning" if row.origin == "ba" else "neutral")
                   for row in profile.items["skill"] if not row.hidden], "Nothing listed.")


def profile_sections(profile: Profile) -> list[tuple[str, list[dict]]]:
    """Every kind of detail but skills, which are shown as badges."""
    sections = []
    for name, kind in KINDS.items():
        if name == "skill":
            continue
        rows = []
        for row in profile.items[name]:
            if row.hidden:
                continue
            primary, secondary, lines = _item(name, row)
            rows.append({"primary": primary, "secondary": secondary, "lines": lines,
                         "badge": source_badge(row), "actions": None})
        sections.append((kind.label, rows))
    return sections
