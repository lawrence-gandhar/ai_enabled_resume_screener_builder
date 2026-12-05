"""What the Academy's controllers share: the services, the signed-in staff member and the 404."""

from litestar import Request
from service_kit.errors import AppError, ErrorCode

from app.modules.academy.services import Services


def services(request: Request) -> Services:
    return request.app.state.academy


async def me(request: Request) -> str | None:
    """The signed-in staff member's participant ID; the Admin has none."""
    return await services(request).exams.participant_id(request.session.get("user"))


async def who(request: Request, owner: str | None) -> str:
    """The audit label: the staff member's name, or the participant ID."""
    names = dict(await services(request).exams.staff_members())
    return names.get(owner, owner or request.session["user"])


def not_found(what: str) -> AppError:
    return AppError(ErrorCode.NOT_FOUND, f"That {what} no longer exists", 404)


def text(form, name: str) -> str:
    value = form.get(name, "")
    return value if isinstance(value, str) else ""


def htmx(request: Request) -> bool:
    """Whether the request came from an HTMX row action, which is answered with a redirect or a message."""
    return request.headers.get("HX-Request") == "true"
