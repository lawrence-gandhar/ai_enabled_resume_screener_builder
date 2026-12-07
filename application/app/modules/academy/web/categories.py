"""The Admin's Categories pages: add, rename, order and switch categories on and off."""

from ai_kit.errors import Rejected
from litestar import Controller, Request, Response, get, post
from litestar.response import Redirect, Template
from service_kit.auth.guards import require
from service_kit.web import actor, app_page, redirect

from app.modules.academy.errors import message
from app.modules.academy.permissions import Permission
from app.modules.academy.presenters import categories as present
from app.modules.academy.web.common import not_found, go, panel, services, text

PATH = present.PATH


def _missing():
    return not_found("category")


def _done(notice: str) -> str:
    return f"{PATH}?notice={notice}"


async def page(request: Request, notice: str = "") -> Template:
    """The category list."""
    nodes = await services(request).category_admin.tree()
    return app_page(request, "academy_admin_categories.html", PATH, title="Categories",
                    subtitle="Add, rename, order and switch off the course categories.",
                    table_data=present.categories_table(nodes), base=PATH, notice=notice)


async def add_panel(request: Request, name: str = "", parent_id: str = "", code: str = "") -> Template:
    """The add form for the side panel; a refused add re-renders it with the reason on the field."""
    nodes = await services(request).category_admin.tree()
    return panel(request, "Add category", PATH,
                 present.add_fields(nodes, name, parent_id, code, message(code) if code else ""), "Add category",
                 "la-plus", error="Fix the highlighted fields." if code else "")


async def details(request: Request, category_id: str, name: str | None = None, code: str = "",
                  notice: str = "") -> Template:
    """One category's details page; a refused rename re-renders it with the reason on the field."""
    found = next((n.category for n in await services(request).category_admin.tree()
                  if n.category.id == category_id), None)
    if found is None:
        raise _missing()
    return app_page(request, "academy_admin_category.html", PATH, title=found.name,
                    subtitle="Rename this category.", back=PATH, base=f"{PATH}/{category_id}", notice=notice,
                    fields=present.name_fields(found.name if name is None else name, message(code) if code else ""),
                    errors={code: True} if code else {})


class CategoryController(Controller):
    path = PATH
    guards = [require(Permission.MANAGE_ACADEMY, "academy")]

    @get()
    async def index(self, request: Request, notice: str = "") -> Template:
        return await page(request, present.NOTICES.get(notice, ""))

    @get("/new")
    async def new(self, request: Request) -> Template:
        return await add_panel(request)

    @post(status_code=200)
    async def create(self, request: Request) -> Response | Template:
        form = await request.form()
        name, parent_id = text(form, "name"), text(form, "parent_id")
        try:
            await services(request).category_admin.add(actor(request), name, parent_id)
        except Rejected as refusal:
            return await add_panel(request, name, parent_id, refusal.code)
        return go(request, _done("added"))

    @get("/{category_id:str}")
    async def show(self, request: Request, category_id: str, notice: str = "") -> Template:
        return await details(request, category_id, notice=present.NOTICES.get(notice, ""))

    @post("/{category_id:str}", status_code=303)
    async def rename(self, request: Request, category_id: str) -> Redirect | Template:
        name = text(await request.form(), "name")
        try:
            renamed = await services(request).category_admin.rename(actor(request), category_id, name)
        except Rejected as refusal:
            return await details(request, category_id, name, refusal.code)
        if renamed is None:
            raise _missing()
        return Redirect(f"{PATH}/{category_id}?notice=renamed", status_code=303)

    @post("/{category_id:str}/move", status_code=200)
    async def move(self, request: Request, category_id: str) -> Response:
        direction = text(await request.form(), "direction")
        if direction not in present.DIRECTIONS or not await services(request).category_admin.move(
                actor(request), category_id, direction):
            raise _missing()
        return redirect(_done("moved"))

    @post("/{category_id:str}/active", status_code=200)
    async def active(self, request: Request, category_id: str) -> Response:
        switch = present.SWITCHES.get(text(await request.form(), "active"))
        if switch is None:
            raise _missing()
        if await services(request).category_admin.set_active(actor(request), category_id, switch) is None:
            raise _missing()
        return redirect(_done("activated" if switch else "deactivated"))


PAGES = [CategoryController]
