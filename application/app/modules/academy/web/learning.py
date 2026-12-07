"""My Learning, enrolling, moving through a course and marking its lessons done."""

from ai_kit.errors import Rejected
from litestar import Controller, Request, get, post
from litestar.response import Redirect, Response, Template
from service_kit.auth.guards import require
from service_kit.web import app_page, redirect, refused

from app.modules.academy import authors
from app.modules.academy.errors import message
from app.modules.academy.permissions import Permission
from app.modules.academy.presenters import courses as courses_present, learning as present
from app.modules.academy.web.common import htmx as _htmx, me as _me, not_found, services, who as _who
from app.modules.academy.web.courses import course_page
from app.modules.academy.web.staff import MY_LEARNING

PATH = courses_present.PATH
# route -> (service method, notice code)
_MOVES = {"enrol": ("enrol", "enrolled"), "start": ("start", "started"), "pause": ("pause", "paused"),
          "resume": ("resume", "resumed"), "unenrol": ("unenrol", "left")}


async def _refuse(request: Request, course_id: str, refusal: Rejected):
    """An HTMX row action shows only the message; a plain form post gets the course page with it."""
    if _htmx(request):
        return refused(request, message(refusal.code))
    return await course_page(request, course_id, message(refusal.code))


async def _done(request: Request, address: str):
    return redirect(address) if _htmx(request) else Redirect(address, status_code=303)


class LearningController(Controller):
    path = "/academy"
    guards = [require(Permission.USE_ACADEMY, "academy")]

    @get()
    async def my_learning(self, request: Request) -> Template:
        me = await _me(request)
        rows = await services(request).learning.mine(me) if me else []
        names = await authors.names(services(request).exams)
        return app_page(request, "academy_learning.html", MY_LEARNING.address, title=MY_LEARNING.title,
                        shelf=MY_LEARNING, lines=present.mine_table(present.mine(rows, names), MY_LEARNING.empty))

    @post("/courses/{course_id:str}/{action:str}", status_code=200)
    async def move(self, request: Request, course_id: str, action: str) -> Redirect | Response | Template:
        if action not in _MOVES:
            raise not_found("page")
        method, notice = _MOVES[action]
        me = await _me(request)
        if me is None:
            raise not_found("course")
        try:
            changed = await getattr(services(request).learning, method)(me, await _who(request, me), course_id)
        except Rejected as refusal:
            return await _refuse(request, course_id, refusal)
        if changed is None:
            raise not_found("course")
        return await _done(request, f"{PATH}/{course_id}?notice={notice}")

    @post("/courses/{course_id:str}/lessons/{lesson_id:str}/{action:str}", status_code=200)
    async def mark(self, request: Request, course_id: str, lesson_id: str, action: str) -> Redirect | Response | Template:
        if action not in ("done", "undone"):
            raise not_found("page")
        me = await _me(request)
        if me is None:
            raise not_found("course")
        try:
            changed = await services(request).learning.mark(me, course_id, lesson_id, action == "done")
        except Rejected as refusal:
            return await _refuse(request, course_id, refusal)
        if changed is None:
            raise not_found("lesson")
        return await _done(request, f"{PATH}/{course_id}?lesson={lesson_id}")


PAGES = [LearningController]
