"""Web handlers for matching a requirement."""

from litestar import Controller, Request, Response, get, post
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.web import app_page, page, when

from app.modules.resume_builder.errors import Rejected, message
from app.modules.resume_builder.jobs import ACTIVE
from app.modules.resume_builder.permissions import Permission
from app.modules.resume_builder.web import actor, redirect, services


async def _results_context(request: Request, requirement_id: str, error: str = "") -> dict:
    found = services(request)
    run = await found.matches.latest(requirement_id)
    return {
        "requirement_id": requirement_id, "run": run, "error": error,
        "failure": message(run.error_code) if run and run.status == "failed" else "",
        "polling": bool(run and run.status in ACTIVE), "cvs": await found.cvs.existing(requirement_id),
        "started": when(run.created_at) if run else "",
    }


class MatchController(Controller):
    path = "/requirements/{requirement_id:str}"
    guards = [require(Permission.RUN_MATCHES, "matches")]

    @get("/matches")
    async def matches(self, request: Request, requirement_id: str) -> Template:
        requirement = await services(request).requirements.get(requirement_id)
        context = await _results_context(request, requirement_id)
        if context["run"] and context["run"].status == "ready":
            await request.app.state.audit.record(actor(request), "match.view", requirement.title, "success")
        return app_page(request, "matches.html", "/requirements", title="Matches", requirement=requirement, **context)

    @get("/results")
    async def results(self, request: Request, requirement_id: str) -> Template:
        await services(request).requirements.get(requirement_id)
        return page(request, "results_region.html", **await _results_context(request, requirement_id))

    @post("/match", status_code=200)
    async def start(self, request: Request, requirement_id: str) -> Template:
        error = ""
        try:
            await services(request).matches.start(actor(request), requirement_id)
        except Rejected as refused:
            error = message(refused.code)
        return page(request, "results_region.html", **await _results_context(request, requirement_id, error))

    @post("/cv/{resume_id:str}", status_code=200, guards=[require(Permission.GENERATE_CVS, "cv")])
    async def create_cv(self, request: Request, requirement_id: str, resume_id: str) -> Response:
        cv = await services(request).cvs.request(actor(request), requirement_id, resume_id)
        return redirect(f"/cv/{cv.id}")
