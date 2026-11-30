from math import ceil

from litestar import Request, get
from litestar.response import Template

from app.audit.presenter import activity_table
from app.auth.guards import require
from app.security.permissions import Permission
from app.web import app_page
from ui_kit import Page

PAGE_SIZE = 25


@get("/audit", guards=[require(Permission.VIEW_AUDIT, "audit")])
async def audit_log(request: Request) -> Template:
    audit = request.app.state.audit
    pages = max(1, ceil(await audit.count() / PAGE_SIZE))
    asked = request.query_params.get("page", "1")
    current = min(max(int(asked), 1), pages) if asked.isdecimal() else 1
    events = await audit.recent(PAGE_SIZE, (current - 1) * PAGE_SIZE)
    return app_page(request, "audit.html", "/audit", title="Audit log", table_data=activity_table(events),
                    pages=Page(current, pages, "/audit"))
