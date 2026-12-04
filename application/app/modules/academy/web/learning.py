"""My Learning, enrolling, moving through a course and marking its lessons done."""

from ai_kit.errors import Rejected
from litestar import Controller, Request, get, post
from litestar.response import Redirect, Template
from service_kit.auth.guards import require
from service_kit.web import app_page

from app.modules.academy.errors import message
from app.modules.academy.permissions import Permission
from app.modules.academy.presenters import courses as courses_present, learning as present
from app.modules.academy.web.common import me as _me, not_found, services, who as _who
from app.modules.academy.web.courses import course_page
from app.modules.academy.web.staff import MY_LEARNING

PATH = courses_present.PATH
# route -> (service method, notice code)
_MOVES = {"enrol": ("enrol", "enrolled"), "start": ("start", "started"), "pause": ("pause", "paused"),
          "resume": ("resume", "resumed"), "unenrol": ("unenrol", "left")}


class LearningController(Controller):
    path = "/academy"
    guards = [require(Permission.USE_ACADEMY, "academy")]

    @get()
    async def my_learning(self, request: Request) -> Template:
        me = await _me(request)
        rows = await services(request).learning.mine(me) if me else []
        names = dict(await services(request).exams.staff_members())
        return app_page(request, "academy_learning.html", MY_LEARNING.address, title=MY_LEARNING.title,
                        shelf=MY_LEARNING, lines=present.mine(rows, names))

    @post("/courses/{course_id:str}/{action:str}", status_code=200)
    async def move(self, request: Request, course_id: str, action: str) -> Redirect | Template:
        if action not in _MOVES:
            raise not_found("page")
        method, notice = _MOVES[action]
        me = await _me(request)
        if me is None:
            raise not_found("course")
        try:
            changed = await getattr(services(request).learning, method)(me, await _who(request, me), course_id)
        except Rejected as refusal:
            return await course_page(request, course_id, message(refusal.code))
        if changed is None:
            raise not_found("course")
        return Redirect(f"{PATH}/{course_id}?notice={notice}", status_code=303)

    @post("/courses/{course_id:str}/lessons/{lesson_id:str}/{action:str}", status_code=200)
    async def mark(self, request: Request, course_id: str, lesson_id: str, action: str) -> Redirect | Template:
        if action not in ("done", "undone"):
            raise not_found("page")
        me = await _me(request)
        if me is None:
            raise not_found("course")
        try:
            changed = await services(request).learning.mark(me, course_id, lesson_id, action == "done")
        except Rejected as refusal:
            return await course_page(request, course_id, message(refusal.code))
        if changed is None:
            raise not_found("lesson")
        return Redirect(f"{PATH}/{course_id}", status_code=303)


PAGES = [LearningController]
