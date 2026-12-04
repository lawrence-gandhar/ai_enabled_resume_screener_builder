"""Saving a rating of a course or of a resource used in it."""

from ai_kit.errors import Rejected
from litestar import Controller, Request, post
from litestar.response import Redirect, Template
from service_kit.auth.guards import require

from app.modules.academy.errors import message
from app.modules.academy.permissions import Permission
from app.modules.academy.presenters.courses import PATH
from app.modules.academy.web.common import me as _me, not_found, services, text as _text, who as _who
from app.modules.academy.web.courses import course_page


def _stars(form) -> int:
    """The stars as a number; anything that is not a whole number counts as 0, which the service refuses."""
    try:
        return int(_text(form, "stars"))
    except ValueError:
        return 0


class RatingController(Controller):
    path = "/academy/courses/{course_id:str}"
    guards = [require(Permission.USE_ACADEMY, "academy")]

    @post("/rate", status_code=200)
    async def rate_course(self, request: Request, course_id: str) -> Redirect | Template:
        return await self._save(request, course_id, "rate_course", course_id)

    @post("/resources/{resource_id:str}/rate", status_code=200)
    async def rate_resource(self, request: Request, course_id: str, resource_id: str) -> Redirect | Template:
        return await self._save(request, course_id, "rate_resource", course_id, resource_id)

    async def _save(self, request: Request, course_id: str, method: str, *ids: str) -> Redirect | Template:
        form = await request.form()
        me = await _me(request)
        if me is None:
            raise not_found("course")
        try:
            saved = await getattr(services(request).ratings, method)(
                me, await _who(request, me), *ids, _stars(form), _text(form, "comment"))
        except Rejected as refusal:
            return await course_page(request, course_id, message(refusal.code))
        if saved is None:
            raise not_found("course")
        return Redirect(f"{PATH}/{course_id}?notice=rated", status_code=303)


PAGES = [RatingController]
