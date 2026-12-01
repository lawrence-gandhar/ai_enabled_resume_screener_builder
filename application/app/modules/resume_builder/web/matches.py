"""Web handlers for a requirement's results."""

from litestar import Controller, Request, Response, get, post
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.web import app_page, page

from app.modules.resume_builder.permissions import Permission
from app.modules.resume_builder.presenters import matches as presenter
from app.modules.resume_builder.web import NOTICES, actor, redirect, services


async def _results_context(request: Request, requirement_id: str) -> dict:
    found = services(request)
    view = await found.matches.view(requirement_id)
    return {"requirement_id": requirement_id, "view": view, "cvs": await found.cvs.existing(requirement_id),
            "unfinished": presenter.unfinished_table(requirement_id, view.unfinished)}


def _refused(request: Request, text: str) -> Template:
    """A message only; the page stays as it is."""
    response = page(request, "messages.html", messages=[(text, "danger")])
    response.headers["HX-Reswap"] = "none"
    return response


class MatchController(Controller):
    path = "/requirements/{requirement_id:str}"
    guards = [require(Permission.RUN_MATCHES, "matches")]

    @get("/matches")
    async def matches(self, request: Request, requirement_id: str, q: str = "", notice: str = "") -> Template:
        requirement = await services(request).requirements.get(requirement_id)
        context = await _results_context(request, requirement_id)
        suggestions = await services(request).matches.choices(requirement_id, q)
        await request.app.state.audit.record(actor(request), "match.view", requirement.title, "success")
        return app_page(request, "matches.html", "/requirements", title="Matches", requirement=requirement,
                        query=q, chooser=presenter.choose_cvs(requirement_id, suggestions),
                        notice=NOTICES.get(notice), **context)

    @get("/results")
    async def results(self, request: Request, requirement_id: str, seen: str = "") -> Response:
        # 204 makes HTMX keep the screen as it is.
        if seen and seen == await services(request).matches.version(requirement_id):
            return Response(None, status_code=204)
        return page(request, "results_region.html", **await _results_context(request, requirement_id))

    @post("/rate", status_code=200)
    async def rate(self, request: Request, requirement_id: str) -> Response | Template:
        await services(request).requirements.get(requirement_id)
        ids = (await request.form()).getall("ids", [])
        if not ids:
            return _refused(request, "Tick at least one CV.")
        accepted, _ = await services(request).ratings.choose(
            actor(request), [(requirement_id, resume_id) for resume_id in ids])
        if not accepted:
            return _refused(request, "Nothing to rate: those CVs are deleted or not analyzed.")
        return redirect(f"/requirements/{requirement_id}/matches?notice=rating")

    @post("/remove/{resume_id:str}", status_code=200)
    async def remove(self, request: Request, requirement_id: str, resume_id: str) -> Template:
        await services(request).requirements.get(requirement_id)
        await services(request).ratings.remove(actor(request), requirement_id, resume_id)
        return page(request, "results_region.html", **await _results_context(request, requirement_id))

    @post("/cv/{resume_id:str}", status_code=200, guards=[require(Permission.GENERATE_CVS, "cv")])
    async def create_cv(self, request: Request, requirement_id: str, resume_id: str) -> Response:
        cv = await services(request).cvs.request(actor(request), requirement_id, resume_id)
        return redirect(f"/cv/{cv.id}")
