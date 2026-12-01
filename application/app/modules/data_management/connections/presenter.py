"""Turns connections into the data the shared components display."""

from urllib.parse import quote

from service_kit.web import when
from ui_kit import Action, Actions, Badge, Column, Field, Stacked, Step, Table

from app.modules.data_management.connections.form import ENGINES, TLS_MODES, ConnectionForm
from app.modules.data_management.connections.results import FAILURES, STAGES, TestOutcome
from app.modules.data_management.connections.service import ConnectionView

STAGE_LABELS = {"network": "Network", "encryption": "Encryption", "login": "Login", "database": "Database"}
SECURITY = {"verify-full": "Verified", "verify-ca": "Certificate verified", "require": "Not verified",
            "disable": "Not encrypted"}


def status_badge(view: ConnectionView) -> Badge:
    if not view.enabled:
        return Badge("Disabled", "neutral")
    return {"ok": Badge("Healthy", "success"), "failed": Badge("Failing", "danger")}.get(
        view.status, Badge("Not tested", "warning"))


def _detail(view: ConnectionView) -> str:
    if view.status == "failed":
        return FAILURES.get(view.last_error_code, ("", ""))[1]
    return view.server_version


def connections_table(views: list[ConnectionView], query: str = "") -> Table:
    suffix = f"?q={quote(query)}" if query else ""
    rows = []
    for view in views:
        base = f"/connections/{view.id}"
        toggle = "Disable" if view.enabled else "Enable"
        rows.append({
            "name": Stacked(view.name, f"{view.host}:{view.port}/{view.database}"),
            "engine": ENGINES.get(view.engine, (view.engine, 0))[0],
            "security": SECURITY.get(view.tls_mode, view.tls_mode),
            "status": status_badge(view),
            "tested": Stacked(when(view.last_tested_at), _detail(view)),
            "actions": Actions([
                Action("Test connection", "la-bolt", post=f"{base}/test{suffix}", target="#connections-table"),
                Action("Edit", "la-pen", get=f"{base}/edit"),
                Action(toggle, "la-power-off", post=f"{base}/toggle{suffix}", target="#connections-table",
                       values={"enabled": "false" if view.enabled else "true"}),
            ]),
        })
    columns = [Column("name", "Connection"), Column("engine", "Engine"), Column("security", "Security"),
               Column("status", "Status"), Column("tested", "Last tested"), Column("actions", "")]
    return Table("connections-table", columns, rows, "No connections match your search.")


def attention_table(views: list[ConnectionView]) -> Table:
    rows = [{"name": Stacked(v.name, f"{v.host}:{v.port}/{v.database}"), "problem": _detail(v),
             "tested": when(v.last_tested_at)} for v in views]
    columns = [Column("name", "Connection"), Column("problem", "Problem"), Column("tested", "Last tested")]
    return Table("attention", columns, rows)


def form_sections(values: dict[str, str], errors: dict[str, str], editing: bool) -> list[tuple[str, list[Field]]]:
    def field(name: str, label: str, kind: str = "text", **extra) -> Field:
        return Field(name, label, kind, values.get(name, ""), error=errors.get(name, ""), **extra)

    password_help = ("Leave blank to keep the saved password." if editing
                     else "Encrypted before it is stored. It cannot be viewed afterwards.")
    return [
        ("General", [
            field("name", "Connection name", placeholder="HR system"),
            field("engine", "Engine", "select", options=[(key, label) for key, (label, _) in ENGINES.items()]),
        ]),
        ("Server", [
            field("host", "Host", placeholder="db.example.com",
                  help="For a database on this computer, use host.docker.internal."),
            field("port", "Port"),
            field("database", "Database name"),
        ]),
        ("Login", [
            field("username", "Username", help="Use an account that can only read."),
            field("password", "Password", "password", autocomplete="new-password", help=password_help),
        ]),
        ("Security", [
            field("tls_mode", "Encryption", "select", options=list(TLS_MODES.items())),
            field("ca_certificate", "CA certificate (optional)", "textarea",
                  placeholder="-----BEGIN CERTIFICATE-----",
                  help="Only needed when the server uses a private certificate authority."),
        ]),
    ]


def default_values() -> dict[str, str]:
    return {"engine": "postgresql", "port": "5432", "tls_mode": "verify-full"}


def values_of(source: ConnectionView | ConnectionForm) -> dict[str, str]:
    names = ("name", "engine", "host", "port", "database", "username", "tls_mode", "ca_certificate")
    return {name: str(getattr(source, name)) for name in names}


def destination(values: dict[str, str]) -> str:
    return f"{values['host']}:{values.get('port', '')}" if values.get("host") else "Your database"


def route_steps(tls_mode: str, outcome: TestOutcome | None = None) -> list[Step]:
    stopped = STAGES.index(outcome.stage) if outcome and not outcome.ok else len(STAGES)
    steps = []
    for index, key in enumerate(STAGES):
        label, state = STAGE_LABELS[key], "waiting"
        if outcome:
            state = "passed" if index < stopped else "failed" if index == stopped else "waiting"
        if key == "encryption" and tls_mode == "disable":
            label, state = "Not encrypted", "waiting"
        steps.append(Step(key, label, state))
    return steps
