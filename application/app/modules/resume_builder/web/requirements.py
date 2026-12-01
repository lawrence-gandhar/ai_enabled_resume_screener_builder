"""Web handlers for requirements."""

from litestar import Controller, Request, Response, get, post
from litestar.params import Parameter
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.web import app_page, page

from app.modules.resume_builder.errors import Rejected
from app.modules.resume_builder.paging import link, paged
from app.modules.resume_builder.permissions import Permission
from app.modules.resume_builder.presenters import requirements as presenter
from app.modules.resume_builder.web import NOTICES, FormData, actor, redirect, services


def _requirement_panel(request: Request, values: dict, errors: dict | None = None,
                       requirement_id: str = "") -> Template:
    return page(request, "requirement_panel.html", requirement_id=requirement_id, errors=errors,
                fields=presenter.requirement_fields(values, errors or {}), name=values.get("title", ""))


class RequirementController(Controller):
    path = "/requirements"
    guards = [require(Permission.MANAGE_REQUIREMENTS, "requirements")]

    @get()
    async def index(self, request: Request, q: str = "", notice: str = "",
                    number: int = Parameter(query="page", default=1)) -> Template:
        found = await services(request).requirements.list()
        wanted = q.strip().casefold()
        shown, pages = paged([r for r in found if wanted in r.title.casefold()], number, link("/requirements", q=q))
        return app_page(request, "requirements.html", "/requirements", title="Requirements", query=q,
                        total=len(found), table_data=presenter.requirements_table(shown), pages=pages,
                        notice=NOTICES.get(notice))

    @get("/new")
    async def new(self, request: Request) -> Template:
        return _requirement_panel(request, {})

    @get("/{requirement_id:str}/edit")
    async def edit(self, request: Request, requirement_id: str) -> Template:
        found = await services(request).requirements.get(requirement_id)
        return _requirement_panel(request, presenter.requirement_values(found), requirement_id=found.id)

    @post(status_code=200)
    async def create(self, request: Request, data: FormData) -> Response | Template:
        try:
            await services(request).requirements.create(actor(request), data)
        except Rejected as refused:
            return _requirement_panel(request, data, refused.errors)
        return redirect("/requirements?notice=created")

    @post("/{requirement_id:str}", status_code=200)
    async def update(self, request: Request, requirement_id: str, data: FormData) -> Response | Template:
        try:
            await services(request).requirements.update(actor(request), requirement_id, data)
        except Rejected as refused:
            return _requirement_panel(request, data, refused.errors, requirement_id)
        return redirect("/requirements?notice=updated")

    @post("/{requirement_id:str}/delete", status_code=200)
    async def remove(self, request: Request, requirement_id: str) -> Response:
        await services(request).requirements.delete(actor(request), requirement_id)
        return redirect("/requirements?notice=deleted")
