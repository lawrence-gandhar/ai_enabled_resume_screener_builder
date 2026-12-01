"""People, their profiles and their files as data for the shared components."""

from service_kit.web import when
from ui_kit import Action, Actions, Badge, Badges, Column, Stacked, Table

from app.modules.resume_builder.errors import message
from app.modules.resume_builder.jobs import is_busy
from app.modules.resume_builder.models import Resume
from app.modules.resume_builder.people.kinds import KINDS
from app.modules.resume_builder.people.models import Person
from app.modules.resume_builder.people.service import Profile

STATUSES = {"queued": Badge("Queued", "warning"), "processing": Badge("Processing", "warning"),
            "ready": Badge("Ready", "success"), "failed": Badge("Failed", "danger")}
FROM_BA = Badge("From BA", "warning")
HIDDEN = Badge("Hidden", "neutral")


def _person_actions(person: Person, readable: bool) -> Actions:
    actions = [Action("Open profile", "la-eye", href=f"/people/{person.id}")]
    if readable:
        actions.append(Action("Read skills from CV", "la-magic", post=f"/people/{person.id}/read",
                              target="#people-region"))
    return Actions(actions)


def people_table(people: list[Person], skills: dict[str, list[str]], fits: dict[str, Badges],
                 file_counts: dict[str, int], readable: set[str],
                 empty: str = "No people match your search.") -> Table:
    rows = [{
        "name": Stacked(person.name, person.headline),
        "email": person.email or Badge("No email", "warning"),
        "skills": Badges([Badge(name) for name in skills.get(person.id, [])], "None listed"),
        "fits": fits[person.id],
        "files": file_counts.get(person.id, 0),
        "actions": _person_actions(person, person.id in readable),
    } for person in people]
    columns = [Column("name", "Name"), Column("email", "Email"), Column("skills", "Skills"),
               Column("fits", "Fits requirements"), Column("files", "CVs"), Column("actions", "")]
    return Table("people-table", columns, rows, empty)


def _file_actions(resume: Resume, target: str, back: dict) -> list[Action]:
    base = f"/people/files/{resume.id}"
    actions = []
    if not resume.is_read and not is_busy(resume):
        actions.append(Action("Try again", "la-redo", post=f"{base}/retry", target=target, values=back))
    actions.append(Action("Delete CV", "la-trash", post=f"{base}/delete", target=target, values=back,
                          confirm=f"Delete {resume.filename}? Details that only this CV states are removed."))
    return actions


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
    """Files that have not become part of a profile: waiting or failed."""
    return _files("uploads-table", resumes, lambda r: _file_actions(r, "#people-region", {}))


def person_files(person: Person, resumes: list[Resume], fits: dict[str, Badges]) -> Table:
    def actions(resume: Resume) -> list[Action]:
        download = Action("Download", "la-download", href=f"/people/{person.id}/files/{resume.id}")
        return [download, *_file_actions(resume, "#person-region", {"back": "person"})]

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
    return Badges([Badge(" · ".join(v for v in (row.name, row.years) if v) + (" (From BA)" if row.origin == "ba" else ""),
                         "warning" if row.origin == "ba" else "neutral")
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
                         "badge": FROM_BA if row.origin == "ba" else None, "actions": None})
        sections.append((kind.label, rows))
    return sections
