"""Web handlers for tailored CVs."""

from ai_kit.errors import Rejected
from litestar import Controller, Request, Response, get
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.web import app_page, page

from app.modules.resume_builder.errors import message
from app.modules.resume_builder.jobs import ACTIVE
from app.modules.resume_builder.permissions import Permission
from app.modules.resume_builder.web import actor, services


async def _cv_context(request: Request, cv_id: str) -> dict:
    found = services(request)
    cv = await found.cvs.get(cv_id)
    return {
        "cv": cv, "resume": await found.resumes.get(cv.resume_id),
        "requirement": await found.requirements.get(cv.requirement_id),
        "failure": message(cv.error_code) if cv.status == "failed" else "",
        "polling": cv.status in ACTIVE,
    }


class CVController(Controller):
    path = "/cv/{cv_id:str}"
    guards = [require(Permission.GENERATE_CVS, "cv")]

    @get()
    async def show(self, request: Request, cv_id: str) -> Template:
        context = await _cv_context(request, cv_id)
        if context["cv"].status == "ready":
            await request.app.state.audit.record(actor(request), "cv.view", context["resume"].filename, "success")
        return app_page(request, "cv.html", "/requirements", title="Tailored CV", **context)

    @get("/status")
    async def status(self, request: Request, cv_id: str) -> Template:
        return page(request, "cv_region.html", **await _cv_context(request, cv_id))

    @get("/pdf")
    async def pdf(self, request: Request, cv_id: str) -> Response:
        try:
            filename, data = await services(request).cvs.pdf(actor(request), cv_id)
        except Rejected as refused:
            return Response({"code": refused.code, "message": message(refused.code)}, status_code=409)
        return Response(data, media_type="application/pdf",
                        headers={"content-disposition": f'attachment; filename="{filename}"'})
