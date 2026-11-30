"""Helpers shared by page handlers."""

from litestar import Request
from litestar.response import Template
from litestar.utils.scope.state import ScopeState


def page(request: Request, template_name: str, status_code: int = 200, **context) -> Template:
    context["csrf_token"] = ScopeState.from_scope(request.scope).csrf_token
    return Template(template_name=template_name, context=context, status_code=status_code)
