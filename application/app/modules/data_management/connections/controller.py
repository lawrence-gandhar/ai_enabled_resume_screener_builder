from typing import Annotated

from litestar import Controller, Request, Response, get, post
from litestar.enums import RequestEncodingType
from litestar.params import Body
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.web import app_page, page

from app.modules.data_management.connections import presenter
from app.modules.data_management.connections.results import TestOutcome
from app.modules.data_management.connections.service import ConnectionService, InvalidConnection
from app.modules.data_management.permissions import Permission

FormData = Annotated[dict[str, str], Body(media_type=RequestEncodingType.URL_ENCODED)]
NOTICES = {"created": "Connection saved. Test it before it can be used.", "updated": "Changes saved.",
           "deleted": "Connection deleted."}


def _service(request: Request) -> ConnectionService:
    return request.app.state.connections


def _actor(request: Request) -> str:
    return request.session["user"]


def _go_to_list(notice: str) -> Response:
    return Response(None, status_code=204, headers={"HX-Redirect": f"/connections?notice={notice}"})


def _matching(views: list, query: str) -> list:
    wanted = query.casefold()
    return [v for v in views if wanted in f"{v.name} {v.host} {v.database}".casefold()]


def _panel(request: Request, values: dict[str, str], errors: dict[str, str] | None = None,
           connection_id: str = "") -> Template:
    errors = errors or {}
    return page(
        request, "connection_panel.html", connection_id=connection_id,
        title="Edit connection" if connection_id else "Add connection",
        sections=presenter.form_sections(values, errors, bool(connection_id)), errors=errors,
        destination=presenter.destination(values),
        steps=presenter.route_steps(values.get("tls_mode", "")), name=values.get("name", ""))


async def _region(request: Request, query: str, message: str, tone: str = "success") -> Template:
    views = _matching(await _service(request).list(), query)
    return page(request, "connection_region.html", table_data=presenter.connections_table(views, query),
                message=message, tone=tone)


class ConnectionController(Controller):
    path = "/connections"
    guards = [require(Permission.MANAGE_CONNECTIONS, "connections")]

    @get()
    async def index(self, request: Request, q: str = "", notice: str = "") -> Template:
        views = await _service(request).list()
        return app_page(request, "connections.html", "/connections", title="Connections", query=q,
                        total=len(views), table_data=presenter.connections_table(_matching(views, q), q),
                        notice=NOTICES.get(notice))

    @get("/new")
    async def new(self, request: Request) -> Template:
        return _panel(request, presenter.default_values())

    @get("/{connection_id:str}/edit")
    async def edit(self, request: Request, connection_id: str) -> Template:
        view = await _service(request).get(connection_id)
        return _panel(request, presenter.values_of(view), connection_id=view.id)

    @post(status_code=200)
    async def create(self, request: Request, data: FormData) -> Response | Template:
        try:
            await _service(request).create(_actor(request), data)
        except InvalidConnection as invalid:
            return _panel(request, data, invalid.errors)
        return _go_to_list("created")

    @post("/test", status_code=200)
    async def test_unsaved(self, request: Request, data: FormData) -> Template:
        try:
            outcome = await _service(request).test_form(_actor(request), data, data.get("connection_id") or None)
            message = outcome.message
        except InvalidConnection as invalid:
            outcome, message = None, " ".join(invalid.errors.values())
        return page(request, "route.html", destination=presenter.destination(data), message=message,
                    steps=presenter.route_steps(data.get("tls_mode", ""), outcome))

    @post("/{connection_id:str}", status_code=200)
    async def update(self, request: Request, connection_id: str, data: FormData) -> Response | Template:
        try:
            await _service(request).update(_actor(request), connection_id, data)
        except InvalidConnection as invalid:
            return _panel(request, data, invalid.errors, connection_id)
        return _go_to_list("updated")

    @post("/{connection_id:str}/test", status_code=200)
    async def test(self, request: Request, connection_id: str, q: str = "") -> Template:
        outcome: TestOutcome = await _service(request).test_saved(_actor(request), connection_id)
        name = (await _service(request).get(connection_id)).name
        return await _region(request, q, f"{name}: {outcome.message}", "success" if outcome.ok else "danger")

    @post("/{connection_id:str}/toggle", status_code=200)
    async def toggle(self, request: Request, connection_id: str, data: FormData, q: str = "") -> Template:
        enabled = data.get("enabled") == "true"
        view = await _service(request).set_enabled(_actor(request), connection_id, enabled)
        return await _region(request, q, f"{view.name} {'enabled' if enabled else 'disabled'}.")

    @post("/{connection_id:str}/delete", status_code=200)
    async def remove(self, request: Request, connection_id: str) -> Response:
        await _service(request).delete(_actor(request), connection_id)
        return _go_to_list("deleted")
