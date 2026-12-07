"""What the Academy's controllers share: the services, the signed-in staff member and the 404."""

from litestar import Request
from litestar.response import Redirect, Response, Template
from service_kit.errors import AppError, ErrorCode
from service_kit.web import page, redirect

from app.modules.academy import authors
from app.modules.academy.permissions import Permission
from app.modules.academy.services import Services


def services(request: Request) -> Services:
    return request.app.state.academy


async def me(request: Request) -> str | None:
    """The signed-in staff member's participant ID; the Admin has none."""
    return await services(request).exams.participant_id(request.session.get("user"))


async def who(request: Request, owner: str | None) -> str:
    """The audit label: the staff member's name, or the participant ID."""
    names = await authors.names(services(request).exams)
    return names.get(owner, owner or request.session["user"])


async def author(request: Request) -> str | None:
    """Who writes courses and resources: the staff member, or the Admin."""
    staff_id = await me(request)
    if staff_id:
        return staff_id
    state = request.app.state
    actor = await state.authenticator.actor_for(request.session.get("user"))
    return authors.ADMIN if state.permissions.allows(actor, Permission.MANAGE_ACADEMY, "academy") else None


def not_found(what: str) -> AppError:
    return AppError(ErrorCode.NOT_FOUND, f"That {what} no longer exists", 404)


def text(form, name: str) -> str:
    value = form.get(name, "")
    return value if isinstance(value, str) else ""


def htmx(request: Request) -> bool:
    """Whether the request came from an HTMX row action, which is answered with a redirect or a message."""
    return request.headers.get("HX-Request") == "true"


def panel(request: Request, title: str, action: str, fields: list, submit: str, icon: str, *,
          multipart: bool = False, error: str = "") -> Template:
    """A form for the shared side panel; a refusal re-renders it with the reason."""
    return page(request, "academy_panel.html", title=title, action=action, fields=fields, submit=submit, icon=icon,
                multipart=multipart, error=error)


def go(request: Request, url: str) -> Response:
    """Where a saved form leads: an HTMX post (the side panel) is redirected by header, a plain post by 303."""
    return redirect(url) if htmx(request) else Redirect(url, status_code=303)
