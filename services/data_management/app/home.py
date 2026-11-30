from litestar import Request, get
from litestar.response import Template

from app.auth.guards import require
from app.health import run_checks
from app.security.permissions import Permission
from app.web import page
from ui_kit import NavItem, Tile


@get("/", guards=[require(Permission.MANAGE_CONNECTIONS, "home")])
async def home(request: Request) -> Template:
    results = await run_checks(request.app.state.health_checks)
    tiles = [
        Tile(name.title(), "Available" if result == "ok" else "Unavailable",
             "la-check-circle" if result == "ok" else "la-exclamation-triangle",
             "success" if result == "ok" else "danger")
        for name, result in results.items()
    ]
    return page(request, "home.html", title="Home", tiles=tiles, actor_name=request.session.get("user"),
                nav=[NavItem("Home", "/", "la-home", active=True)])
