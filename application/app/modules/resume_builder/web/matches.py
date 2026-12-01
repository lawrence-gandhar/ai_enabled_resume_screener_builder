"""Web handlers for a requirement's results."""

from litestar import Controller, Request, Response, get, post
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.web import app_page, page

from app.modules.resume_builder.permissions import Permission
from app.modules.resume_builder.web import actor, redirect, services


async def _results_context(request: Request, requirement_id: str) -> dict:
    found = services(request)
    return {"requirement_id": requirement_id, "view": await found.matches.view(requirement_id),
            "cvs": await found.cvs.existing(requirement_id)}


class MatchController(Controller):
    path = "/requirements/{requirement_id:str}"
    guards = [require(Permission.RUN_MATCHES, "matches")]

    @get("/matches")
    async def matches(self, request: Request, requirement_id: str) -> Template:
        requirement = await services(request).requirements.get(requirement_id)
        context = await _results_context(request, requirement_id)
        await request.app.state.audit.record(actor(request), "match.view", requirement.title, "success")
        return app_page(request, "matches.html", "/requirements", title="Matches", requirement=requirement, **context)

    @get("/results")
    async def results(self, request: Request, requirement_id: str, seen: str = "") -> Response:
        # 204 makes HTMX keep the screen as it is.
        if seen and seen == await services(request).matches.version(requirement_id):
            return Response(None, status_code=204)
        return page(request, "results_region.html", **await _results_context(request, requirement_id))

    @post("/rate", status_code=200)
    async def rate(self, request: Request, requirement_id: str) -> Template:
        await services(request).requirements.get(requirement_id)
        await services(request).matches.rate(actor(request))
        return page(request, "results_region.html", **await _results_context(request, requirement_id))

    @post("/cv/{resume_id:str}", status_code=200, guards=[require(Permission.GENERATE_CVS, "cv")])
    async def create_cv(self, request: Request, requirement_id: str, resume_id: str) -> Response:
        cv = await services(request).cvs.request(actor(request), requirement_id, resume_id)
        return redirect(f"/cv/{cv.id}")
