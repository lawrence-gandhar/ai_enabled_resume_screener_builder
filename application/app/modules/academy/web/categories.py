"""The Admin's Category Management page: add, rename, order and switch categories on and off."""

from ai_kit.errors import Rejected
from litestar import Controller, Request, get, post
from litestar.response import Redirect, Template
from service_kit.auth.guards import require
from service_kit.web import actor, app_page

from app.modules.academy.errors import message
from app.modules.academy.permissions import Permission
from app.modules.academy.presenters import categories as present
from app.modules.academy.web.common import not_found, services, text

PATH = present.PATH


def _missing():
    return not_found("category")


def _done(notice: str) -> Redirect:
    return Redirect(f"{PATH}?notice={notice}", status_code=303)


async def page(request: Request, error: str = "", notice: str = "", name: str = "", parent_id: str = "") -> Template:
    """The category tree; a refused change re-renders it with the reason."""
    nodes = await services(request).category_admin.tree()
    return app_page(request, "academy_admin_categories.html", PATH, title="Category Management",
                    subtitle="Add, rename, order and switch off the course categories.",
                    fields=present.add_fields(nodes, name, parent_id), rows=present.rows(nodes), base=PATH,
                    error=error, notice=notice)


class CategoryController(Controller):
    path = PATH
    guards = [require(Permission.MANAGE_ACADEMY, "academy")]

    @get()
    async def index(self, request: Request, notice: str = "") -> Template:
        return await page(request, notice=present.NOTICES.get(notice, ""))

    @post(status_code=200)
    async def create(self, request: Request) -> Redirect | Template:
        form = await request.form()
        name, parent_id = text(form, "name"), text(form, "parent_id")
        try:
            await services(request).category_admin.add(actor(request), name, parent_id)
        except Rejected as refusal:
            return await page(request, error=message(refusal.code), name=name, parent_id=parent_id)
        return _done("added")

    @post("/{category_id:str}/rename", status_code=200)
    async def rename(self, request: Request, category_id: str) -> Redirect | Template:
        try:
            renamed = await services(request).category_admin.rename(actor(request), category_id,
                                                                   text(await request.form(), "name"))
        except Rejected as refusal:
            return await page(request, error=message(refusal.code))
        if renamed is None:
            raise _missing()
        return _done("renamed")

    @post("/{category_id:str}/move", status_code=200)
    async def move(self, request: Request, category_id: str) -> Redirect:
        direction = text(await request.form(), "direction")
        if direction not in present.DIRECTIONS or not await services(request).category_admin.move(
                actor(request), category_id, direction):
            raise _missing()
        return _done("moved")

    @post("/{category_id:str}/active", status_code=200)
    async def active(self, request: Request, category_id: str) -> Redirect:
        switch = present.SWITCHES.get(text(await request.form(), "active"))
        if switch is None:
            raise _missing()
        if await services(request).category_admin.set_active(actor(request), category_id, switch) is None:
            raise _missing()
        return _done("activated" if switch else "deactivated")


PAGES = [CategoryController]
