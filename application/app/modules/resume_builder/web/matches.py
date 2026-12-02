"""Web handlers for a requirement's results."""

from litestar import Controller, Request, Response, get, post
from litestar.params import Parameter
from litestar.response import Redirect, Template
from service_kit import paging
from service_kit.auth.guards import require
from service_kit.paging import link, paged
from service_kit.web import actor, app_page, page, redirect, refused
from ui_kit import Page

from app.modules.resume_builder.permissions import Permission
from app.modules.resume_builder.presenters import batches as batch_presenter
from app.modules.resume_builder.presenters import compare as compare_presenter
from app.modules.resume_builder.presenters import matches as presenter
from app.modules.resume_builder.web import NOTICES, services


MIN_COMPARED, MAX_COMPARED = 2, 5


async def _results_context(request: Request, requirement_id: str, number: int = 1, choose: int = 1,
                           q: str = "") -> dict:
    found = services(request)
    view = await found.matches.view(requirement_id, number)
    base = link(f"/requirements/{requirement_id}/matches", q=q, choose=choose)
    batch = await found.batches.current("rate")
    return {"requirement_id": requirement_id, "view": view, "cvs": await found.cvs.existing(requirement_id),
            "unfinished": presenter.unfinished_table(requirement_id, view.unfinished),
            "pages": Page(view.page, view.pages, base), "choose": choose, "page_size": paging.PAGE_SIZE,
            "batch": batch_presenter.batch_progress(batch, f"/requirements/{requirement_id}/matches",
                                                    await found.batches.activity(batch.id) if batch else [])}


class MatchController(Controller):
    path = "/requirements/{requirement_id:str}"
    guards = [require(Permission.RUN_MATCHES, "matches")]

    @get("/matches")
    async def matches(self, request: Request, requirement_id: str, q: str = "", notice: str = "",
                      number: int = Parameter(query="page", default=1), choose: int = 1) -> Template:
        requirement = await services(request).requirements.get(requirement_id)
        base = link(f"/requirements/{requirement_id}/matches", q=q, page=number)
        suggestions, choosing = paged(
            await services(request).matches.choices(requirement_id, q), choose, base, "choose")
        context = await _results_context(request, requirement_id, number, choosing.current, q)
        await request.app.state.audit.record(actor(request), "match.view", requirement.title, "success")
        return app_page(request, "matches.html", "/requirements", title="Matches", requirement=requirement,
                        query=q, chooser=presenter.choose_cvs(requirement_id, suggestions), choosing=choosing,
                        notice=NOTICES.get(notice), **context)

    @get("/results")
    async def results(self, request: Request, requirement_id: str, seen: str = "",
                      number: int = Parameter(query="page", default=1), choose: int = 1) -> Response:
        # 204 makes HTMX keep the screen as it is.
        if seen and seen == await services(request).matches.version(requirement_id):
            return Response(None, status_code=204)
        context = await _results_context(request, requirement_id, number, choose)
        return page(request, "results_region.html", **context)

    @get("/compare")
    async def compare(self, request: Request, requirement_id: str) -> Redirect | Template:
        people = list(dict.fromkeys(request.query_params.getall("people", [])))
        back = Redirect(f"/requirements/{requirement_id}/matches?notice=compare_count", status_code=303)
        if not MIN_COMPARED <= len(people) <= MAX_COMPARED:
            return back
        found = await services(request).matches.compare(requirement_id, people)
        if len(found.candidates) < MIN_COMPARED:
            return back
        await request.app.state.audit.record(actor(request), "match.compare", found.requirement.title, "success",
                                             {"people": len(found.candidates)})
        return app_page(request, "compare.html", "/requirements", title="Compare candidates",
                        requirement=found.requirement, matrix=compare_presenter.compare_matrix(found),
                        left_out=found.left_out)

    @post("/rate", status_code=200)
    async def rate(self, request: Request, requirement_id: str) -> Response | Template:
        await services(request).requirements.get(requirement_id)
        ids = (await request.form()).getall("ids", [])
        if not ids:
            return refused(request, "Tick at least one CV.")
        accepted, _ = await services(request).batches.start_rate(
            actor(request), [(requirement_id, resume_id) for resume_id in ids])
        if not accepted:
            return refused(request, "Nothing to rate: those CVs are deleted or not analyzed.")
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
