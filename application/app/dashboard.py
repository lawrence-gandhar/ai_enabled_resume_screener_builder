"""One dashboard for the whole system; each module supplies its own section."""

from litestar import Request, get
from litestar.response import Redirect, Template
from service_kit.audit.presenter import activity_table
from service_kit.auth.guards import require
from service_kit.health import run_checks
from service_kit.web import app_page
from ui_kit import Badge, Column, Table

CHECK_NAMES = {"database": "Application database", "redis": "Job queue"}


@get("/", guards=[require("view_dashboard", "dashboard")])
async def dashboard(request: Request) -> Template | Redirect:
    if request.session.get("staff"):
        return Redirect("/staff", status_code=303)
    state = request.app.state
    sections = [await module.dashboard(request) for module in state.modules]
    checks = await run_checks(state.health_checks)
    rows = [{"name": CHECK_NAMES.get(name, name.title()), "detail": "",
             "status": Badge("Available", "success") if result == "ok" else Badge("Unavailable", "danger")}
            for name, result in checks.items()]
    rows += [row for section in sections for row in section.services]
    services = Table("services", [Column("name", "Service"), Column("status", "Status"), Column("detail", "")], rows)
    return app_page(request, "dashboard.html", "/", title="Dashboard", sections=sections, services=services,
                    activity=activity_table(await state.audit.recent(8), state.product.audit_actions))
