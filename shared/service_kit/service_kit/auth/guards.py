from litestar import Request, Response
from litestar.response import Redirect

from service_kit.errors import AppError, ErrorCode

LOGIN_PATH = "/login"


class LoginRequired(Exception):
    pass


def require(permission: str, target: str):
    """Route guard: the single place web requests are permission checked."""

    def guard(connection, _) -> None:
        state = connection.app.state
        actor = state.authenticator.actor_for(connection.session.get("user"))
        if actor is None:
            raise LoginRequired
        if not state.permissions.allows(actor, permission, target):
            raise AppError(ErrorCode.PERMISSION_DENIED, "Not allowed", 403)

    return guard


def redirect_to_login(request: Request, _: LoginRequired) -> Response:
    if request.headers.get("hx-request"):
        return Response(None, status_code=204, headers={"HX-Redirect": LOGIN_PATH})
    return Redirect(LOGIN_PATH, status_code=303)
