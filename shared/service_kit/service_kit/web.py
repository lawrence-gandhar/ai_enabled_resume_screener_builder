"""Helpers shared by page handlers."""

from datetime import UTC, datetime

from litestar import Request
from litestar.response import Template
from litestar.utils.scope.state import ScopeState

from ui_kit import NavItem

def page(request: Request, template_name: str, status_code: int = 200, **context) -> Template:
    context["csrf_token"] = ScopeState.from_scope(request.scope).csrf_token
    context["brand"] = request.app.state.product.brand
    return Template(template_name=template_name, context=context, status_code=status_code)


def app_page(request: Request, template_name: str, active: str, **context) -> Template:
    """A full page inside the signed-in frame."""
    nav = [NavItem(label, href, icon, href == active, group)
           for label, href, icon, group in request.app.state.product.navigation]
    return page(request, template_name, nav=nav, actor_name=request.session.get("user"), **context)


def when(moment: datetime | None) -> str:
    if moment is None:
        return "Never"
    if moment.tzinfo:
        moment = moment.astimezone(UTC)
    return moment.strftime("%d %b %Y, %H:%M UTC")
