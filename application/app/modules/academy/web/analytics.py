"""The Admin's Analytics page: how many courses, learners and reviews, and where they stand."""

from litestar import Controller, Request, get
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.web import app_page

from app.modules.academy.permissions import Permission
from app.modules.academy.presenters import analytics as present
from app.modules.academy.web.common import services

PATH = present.PATH


class AnalyticsController(Controller):
    path = PATH
    guards = [require(Permission.MANAGE_ACADEMY, "academy")]

    @get()
    async def index(self, request: Request) -> Template:
        report = await services(request).analytics.report()
        return app_page(request, "academy_admin_analytics.html", PATH, title="Analytics",
                        subtitle="Courses, learners and reviews at a glance.", tiles=present.tiles(report),
                        by_status=present.bars(report.by_status), by_category=present.bars(report.by_category),
                        weekly=present.bars(report.weekly), top_table=present.top_table(report.top))


PAGES = [AnalyticsController]
