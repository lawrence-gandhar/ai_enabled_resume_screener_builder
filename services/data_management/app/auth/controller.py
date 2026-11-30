from typing import Annotated

from litestar import Request, get, post
from litestar.enums import RequestEncodingType
from litestar.params import Body
from litestar.response import Redirect, Template

from app.auth.guards import LOGIN_PATH
from app.auth.session import rotate_session
from app.connections.presenter import route_steps
from app.web import page
from ui_kit import Field


def _login_page(request: Request, username: str = "", error: str = "", status_code: int = 200) -> Template:
    fields = [
        Field("username", "Username", value=username, required=True, autocomplete="username"),
        Field("password", "Password", "password", required=True, autocomplete="current-password"),
    ]
    return page(request, "login.html", status_code, title="Log in", fields=fields, error=error,
                steps=route_steps("verify-full"))


@get(LOGIN_PATH)
async def show_login(request: Request) -> Template | Redirect:
    if request.app.state.authenticator.actor_for(request.session.get("user")):
        return Redirect("/", status_code=303)
    return _login_page(request)


@post(LOGIN_PATH, status_code=200)
async def log_in(
    request: Request,
    data: Annotated[dict[str, str], Body(media_type=RequestEncodingType.URL_ENCODED)],
) -> Template | Redirect:
    state = request.app.state
    username, password = str(data.get("username", "")), str(data.get("password", ""))
    client = request.client.host if request.client else "unknown"

    if not await state.limiter.attempt(client):
        await state.audit.record(state.authenticator.known_name(username), "login", "session", "blocked", {"client": client})
        return _login_page(request, error="Too many attempts. Try again later.", status_code=429)

    actor = state.authenticator.verify(username, password)
    if actor is None:
        await state.audit.record(state.authenticator.known_name(username), "login", "session", "failure", {"client": client})
        return _login_page(request, username, "Incorrect username or password", 401)

    await state.limiter.reset(client)
    await state.audit.record(actor.name, "login", "session", "success", {"client": client})
    await rotate_session(request, state.session_config)
    request.set_session({"user": actor.name})
    return Redirect("/", status_code=303)


@post("/logout", status_code=303)
async def log_out(request: Request) -> Redirect:
    state = request.app.state
    if actor := state.authenticator.actor_for(request.session.get("user")):
        await state.audit.record(actor.name, "logout", "session", "success")
    request.clear_session()
    return Redirect(LOGIN_PATH, status_code=303)
