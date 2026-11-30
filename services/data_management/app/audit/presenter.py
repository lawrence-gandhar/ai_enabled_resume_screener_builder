from app.audit.models import AuditEvent
from app.web import when
from ui_kit import Badge, Column, Stacked, Table

ACTIONS = {
    "login": "Logged in", "logout": "Logged out", "connection.create": "Added connection",
    "connection.update": "Changed connection", "connection.delete": "Deleted connection",
    "connection.test": "Tested connection", "connection.test_unsaved": "Tested new settings",
    "connection.enable": "Enabled connection", "connection.disable": "Disabled connection",
}
OUTCOMES = {"success": Badge("Succeeded", "success"), "failure": Badge("Failed", "danger"),
            "blocked": Badge("Blocked", "warning")}


def activity_table(events: list[AuditEvent], table_id: str = "activity") -> Table:
    rows = [{
        "what": Stacked(ACTIONS.get(e.action, e.action), "" if e.target == "session" else e.target),
        "who": e.actor, "result": OUTCOMES.get(e.outcome, Badge(e.outcome)), "when": when(e.occurred_at),
    } for e in events]
    columns = [Column("what", "Activity"), Column("who", "By"), Column("result", "Result"), Column("when", "When")]
    return Table(table_id, columns, rows, "No activity yet.")
