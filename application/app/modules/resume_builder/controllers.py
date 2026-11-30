"""Web handlers for resumes, requirements, matches and CVs."""

from typing import Annotated

from litestar import Controller, Request, Response, get, post
from litestar.datastructures import UploadFile
from litestar.enums import RequestEncodingType
from litestar.params import Body
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.web import app_page, page, when

from app.modules.resume_builder import presenter
from app.modules.resume_builder.container import Services
from app.modules.resume_builder.errors import Rejected, message
from app.modules.resume_builder.jobs import ACTIVE, is_busy
from app.modules.resume_builder.permissions import Permission

MAX_FILES = 20
FormData = Annotated[dict[str, str], Body(media_type=RequestEncodingType.URL_ENCODED)]
NOTICES = {"updated": "Changes saved.", "created": "Requirement saved.", "deleted": "Requirement deleted."}


def _services(request: Request) -> Services:
    return request.app.state.resume_builder


def _actor(request: Request) -> str:
    return request.session["user"]


def _redirect(url: str) -> Response:
    return Response(None, status_code=204, headers={"HX-Redirect": url})


async def _resumes_context(request: Request, query: str = "") -> dict:
    resumes = await _services(request).resumes.list()
    wanted = query.casefold()
    shown = [r for r in resumes if wanted in f"{r.candidate_name} {r.filename} {r.candidate_email}".casefold()]
    return {"table_data": presenter.resumes_table(shown), "total": len(resumes), "query": query,
            "polling": any(is_busy(r) for r in resumes)}


async def _region(request: Request, messages: list[tuple[str, str]] = ()) -> Template:
    return page(request, "resumes_region.html", messages=messages, **await _resumes_context(request))


class ResumeController(Controller):
    path = "/resumes"
    guards = [require(Permission.MANAGE_RESUMES, "resumes")]

    @get()
    async def index(self, request: Request, q: str = "", notice: str = "") -> Template:
        return app_page(request, "resumes.html", "/resumes", title="Resumes", notice=NOTICES.get(notice),
                        max_mb=request.app.state.settings.max_upload_mb, **await _resumes_context(request, q))

    @get("/table")
    async def table(self, request: Request, q: str = "") -> Template:
        return page(request, "resumes_region.html", messages=(), **await _resumes_context(request, q))

    @post(status_code=200)
    async def upload(self, request: Request) -> Template:
        form = await request.form()
        files = [f for f in form.getall("files", []) if isinstance(f, UploadFile) and f.filename]
        if not files:
            return await _region(request, [("Choose at least one PDF file.", "danger")])
        if len(files) > MAX_FILES:
            return await _region(request, [(message("too_many_files"), "danger")])
        messages, added = [], 0
        for file in files:
            try:
                await _services(request).resumes.upload(_actor(request), file.filename, await file.read())
                added += 1
            except Rejected as refused:
                messages.append((f"{file.filename}: {message(refused.code)}", "danger"))
        if added:
            messages.append((f"{added} resume{'s' if added > 1 else ''} uploaded.", "success"))
        return await _region(request, messages)

    @get("/{resume_id:str}/edit")
    async def edit(self, request: Request, resume_id: str) -> Template:
        resume = await _services(request).resumes.get(resume_id)
        return page(request, "candidate_panel.html", resume=resume, fields=presenter.candidate_fields(resume))

    @post("/{resume_id:str}", status_code=200)
    async def update(self, request: Request, resume_id: str, data: FormData) -> Response | Template:
        service = _services(request).resumes
        try:
            await service.update_candidate(
                _actor(request), resume_id, data.get("candidate_name", ""), data.get("candidate_email", ""))
        except Rejected as refused:
            resume = await service.get(resume_id)
            return page(request, "candidate_panel.html", resume=resume,
                        fields=presenter.candidate_fields(resume, data, refused.errors))
        return _redirect("/resumes?notice=updated")

    @post("/{resume_id:str}/retry", status_code=200)
    async def retry(self, request: Request, resume_id: str) -> Template:
        try:
            await _services(request).resumes.retry(_actor(request), resume_id)
        except Rejected as refused:
            return await _region(request, [(message(refused.code), "danger")])
        return await _region(request)

    @post("/{resume_id:str}/delete", status_code=200)
    async def remove(self, request: Request, resume_id: str) -> Template:
        resume = await _services(request).resumes.delete(_actor(request), resume_id)
        return await _region(request, [(f"{resume.filename} deleted.", "success")])


def _requirement_panel(request: Request, values: dict, errors: dict | None = None,
                       requirement_id: str = "") -> Template:
    return page(request, "requirement_panel.html", requirement_id=requirement_id, errors=errors,
                fields=presenter.requirement_fields(values, errors or {}), name=values.get("title", ""))


async def _results_context(request: Request, requirement_id: str, error: str = "") -> dict:
    services = _services(request)
    run = await services.matches.latest(requirement_id)
    return {
        "requirement_id": requirement_id, "run": run, "error": error,
        "failure": message(run.error_code) if run and run.status == "failed" else "",
        "polling": bool(run and run.status in ACTIVE), "cvs": await services.cvs.existing(requirement_id),
        "started": when(run.created_at) if run else "",
    }


class RequirementController(Controller):
    path = "/requirements"
    guards = [require(Permission.MANAGE_REQUIREMENTS, "requirements")]

    @get()
    async def index(self, request: Request, notice: str = "") -> Template:
        found = await _services(request).requirements.list()
        return app_page(request, "requirements.html", "/requirements", title="Requirements",
                        total=len(found), table_data=presenter.requirements_table(found), notice=NOTICES.get(notice))

    @get("/new")
    async def new(self, request: Request) -> Template:
        return _requirement_panel(request, {})

    @get("/{requirement_id:str}/edit")
    async def edit(self, request: Request, requirement_id: str) -> Template:
        found = await _services(request).requirements.get(requirement_id)
        return _requirement_panel(request, presenter.requirement_values(found), requirement_id=found.id)

    @post(status_code=200)
    async def create(self, request: Request, data: FormData) -> Response | Template:
        try:
            await _services(request).requirements.create(_actor(request), data)
        except Rejected as refused:
            return _requirement_panel(request, data, refused.errors)
        return _redirect("/requirements?notice=created")

    @post("/{requirement_id:str}", status_code=200)
    async def update(self, request: Request, requirement_id: str, data: FormData) -> Response | Template:
        try:
            await _services(request).requirements.update(_actor(request), requirement_id, data)
        except Rejected as refused:
            return _requirement_panel(request, data, refused.errors, requirement_id)
        return _redirect("/requirements?notice=updated")

    @post("/{requirement_id:str}/delete", status_code=200)
    async def remove(self, request: Request, requirement_id: str) -> Response:
        await _services(request).requirements.delete(_actor(request), requirement_id)
        return _redirect("/requirements?notice=deleted")


class MatchController(Controller):
    path = "/requirements/{requirement_id:str}"
    guards = [require(Permission.RUN_MATCHES, "matches")]

    @get("/matches")
    async def matches(self, request: Request, requirement_id: str) -> Template:
        requirement = await _services(request).requirements.get(requirement_id)
        context = await _results_context(request, requirement_id)
        if context["run"] and context["run"].status == "ready":
            await request.app.state.audit.record(_actor(request), "match.view", requirement.title, "success")
        return app_page(request, "matches.html", "/requirements", title="Matches", requirement=requirement, **context)

    @get("/results")
    async def results(self, request: Request, requirement_id: str) -> Template:
        await _services(request).requirements.get(requirement_id)
        return page(request, "results_region.html", **await _results_context(request, requirement_id))

    @post("/match", status_code=200)
    async def start(self, request: Request, requirement_id: str) -> Template:
        error = ""
        try:
            await _services(request).matches.start(_actor(request), requirement_id)
        except Rejected as refused:
            error = message(refused.code)
        return page(request, "results_region.html", **await _results_context(request, requirement_id, error))

    @post("/cv/{resume_id:str}", status_code=200, guards=[require(Permission.GENERATE_CVS, "cv")])
    async def create_cv(self, request: Request, requirement_id: str, resume_id: str) -> Response:
        cv = await _services(request).cvs.request(_actor(request), requirement_id, resume_id)
        return _redirect(f"/cv/{cv.id}")


async def _cv_context(request: Request, cv_id: str) -> dict:
    services = _services(request)
    cv = await services.cvs.get(cv_id)
    return {
        "cv": cv, "resume": await services.resumes.get(cv.resume_id),
        "requirement": await services.requirements.get(cv.requirement_id),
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
            await request.app.state.audit.record(_actor(request), "cv.view", context["resume"].filename, "success")
        return app_page(request, "cv.html", "/requirements", title="Tailored CV", **context)

    @get("/status")
    async def status(self, request: Request, cv_id: str) -> Template:
        return page(request, "cv_region.html", **await _cv_context(request, cv_id))

    @get("/pdf")
    async def pdf(self, request: Request, cv_id: str) -> Response:
        try:
            filename, data = await _services(request).cvs.pdf(_actor(request), cv_id)
        except Rejected as refused:
            return Response({"code": refused.code, "message": message(refused.code)}, status_code=409)
        return Response(data, media_type="application/pdf",
                        headers={"content-disposition": f'attachment; filename="{filename}"'})
