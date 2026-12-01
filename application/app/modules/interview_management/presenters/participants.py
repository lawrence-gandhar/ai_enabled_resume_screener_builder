"""Participants as data for the shared components."""

from ui_kit import Action, Actions, Badge, Column, Field, Stacked, Table

from app.modules.interview_management.models import Participant

PATH = "/interview/participants"
KINDS = {"staff": "Staff", "candidate": "Candidate"}


def status(participant: Participant) -> Badge:
    return Badge("Enabled", "success") if participant.enabled else Badge("Disabled", "neutral")


def participants_table(participants: list[Participant], empty: str) -> Table:
    columns = [Column("name", "Name"), Column("kind", "Type"), Column("status", "Status"), Column("actions", "")]
    return Table("participants-table", columns, [_row(p) for p in participants], empty)


def _row(participant: Participant) -> dict:
    base = f"{PATH}/{participant.id}"
    change = "disable" if participant.enabled else "enable"
    actions = [
        Action("Edit", "la-pen", get=f"{base}/edit"),
        Action("Reset password", "la-key", get=f"{base}/password"),
        Action(change.title(), "la-ban" if participant.enabled else "la-check", post=f"{base}/{change}",
               target="#participants-table"),
        Action("Delete", "la-trash", post=f"{base}/delete", target="#participants-table",
               confirm="Delete this participant and their test assignments?"),
    ]
    return {"name": Stacked(participant.name, participant.username), "kind": KINDS[participant.kind],
            "status": status(participant), "actions": Actions(actions)}


def _field(values: dict, errors: dict, name: str, label: str, kind: str = "text", **extra) -> Field:
    return Field(name, label, kind, str(values.get(name, "")), error=errors.get(name, ""), **extra)


def password_field(errors: dict[str, str]) -> Field:
    return Field("password", "Password", "password", autocomplete="new-password", error=errors.get("password", ""),
                 help="At least 8 characters. Leave empty to have one generated.")


def details_fields(values: dict[str, str], errors: dict[str, str]) -> list[Field]:
    """What can be changed after the account is made."""
    return [_field(values, errors, "name", "Name", required=True),
            _field({"kind": "candidate"} | values, errors, "kind", "Type", "select", options=list(KINDS.items()))]


def new_fields(values: dict[str, str], errors: dict[str, str]) -> list[Field]:
    name, kind = details_fields(values, errors)
    username = _field(values, errors, "username", "Username", required=True,
                      help="Used to log in. It cannot be changed later.")
    return [name, username, kind, password_field(errors)]
