"""The Admin's Academy pages: every course, its learners and comments, unpublish and republish."""

from litestar import Controller, Request, get, post
from litestar.response import Redirect, Template
from service_kit.auth.guards import require
from service_kit.web import app_page, actor

from app.modules.academy.permissions import Permission
from app.modules.academy.presenters import admin as present
from app.modules.academy.web.common import not_found, services

PATH = present.PATH


def _missing():
    return not_found("course")


class AdminController(Controller):
    path = PATH
    guards = [require(Permission.MANAGE_ACADEMY, "academy")]

    @get()
    async def index(self, request: Request) -> Template:
        return app_page(request, "academy_admin_courses.html", PATH, title="Academy courses",
                        subtitle="Every course, its author and learners.",
                        courses=present.rows(await services(request).admin.courses()))

    @get("/{course_id:str}")
    async def show(self, request: Request, course_id: str, notice: str = "") -> Template:
        found = await services(request).admin.detail(course_id)
        if found is None:
            raise _missing()
        return app_page(request, "academy_admin_course.html", PATH, title=found.course.title,
                        subtitle="Learners, ratings and lessons.", course=present.detail(found),
                        notice=present.NOTICES.get(notice, ""), back=PATH)

    @post("/{course_id:str}/unpublish", status_code=200)
    async def unpublish(self, request: Request, course_id: str) -> Redirect:
        return await self._change(request, course_id, "unpublish", "unpublished")

    @post("/{course_id:str}/republish", status_code=200)
    async def republish(self, request: Request, course_id: str) -> Redirect:
        return await self._change(request, course_id, "republish", "republished")

    async def _change(self, request: Request, course_id: str, action: str, notice: str) -> Redirect:
        changed = await getattr(services(request).admin, action)(actor(request), course_id)
        if changed is None:
            raise _missing()
        return Redirect(f"{PATH}/{course_id}?notice={notice}", status_code=303)


PAGES = [AdminController]
