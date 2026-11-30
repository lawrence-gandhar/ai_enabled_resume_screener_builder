from litestar import Request, get
from litestar.response import Template

from app.audit.presenter import activity_table
from app.auth.guards import require
from app.connections.presenter import attention_table
from app.health import run_checks
from app.security.permissions import Permission
from app.web import app_page
from ui_kit import Badge, Column, Table, Tile

SERVICE_NAMES = {"database": "Application database", "redis": "Job queue"}


@get("/", guards=[require(Permission.MANAGE_CONNECTIONS, "dashboard")])
async def dashboard(request: Request) -> Template:
    state = request.app.state
    views = await state.connections.list()
    healthy = sum(v.usable for v in views)
    failing = [v for v in views if v.enabled and v.status == "failed"]
    untested = sum(v.enabled and v.status == "untested" for v in views)
    tiles = [
        Tile("Connections", str(len(views)), "la-plug"),
        Tile("Healthy", str(healthy), "la-check-circle", "success" if healthy else "neutral"),
        Tile("Failing", str(len(failing)), "la-exclamation-triangle", "danger" if failing else "neutral"),
        Tile("Not tested", str(untested), "la-clock"),
    ]
    results = await run_checks(state.health_checks)
    services = Table("services", [Column("name", "Service"), Column("status", "Status")], [
        {"name": SERVICE_NAMES.get(name, name.title()),
         "status": Badge("Available", "success") if result == "ok" else Badge("Unavailable", "danger")}
        for name, result in results.items()])
    return app_page(
        request, "dashboard.html", "/", title="Dashboard", tiles=tiles, total=len(views), services=services,
        attention=attention_table(failing) if failing else None,
        activity=activity_table(await state.audit.recent(6)))
