"""The Reviews page: the courses assigned to the signed-in staff member."""

from litestar import Controller, Request, get
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.web import app_page

from app.modules.academy import authors
from app.modules.academy.permissions import Permission
from app.modules.academy.presenters import courses as present, reviews as review
from app.modules.academy.web.common import me as _me, services
from app.modules.academy.web.staff import REVIEWS


class ReviewController(Controller):
    path = "/academy"
    guards = [require(Permission.USE_ACADEMY, "academy")]

    @get("/reviews")
    async def reviews(self, request: Request) -> Template:
        me = await _me(request)
        found = await services(request).reviews.assigned_to(me) if me else []
        names = await authors.names(services(request).exams)
        return app_page(request, "academy_reviews.html", REVIEWS.address, title=REVIEWS.title,
                        subtitle=REVIEWS.subtitle, courses=review.assigned(found, names, present.FORMER, REVIEWS.empty))


PAGES = [ReviewController]
