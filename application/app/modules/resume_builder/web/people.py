"""Web handlers for people and the CVs uploaded for them."""

from urllib.parse import quote

from litestar import Controller, Request, Response, get, post
from litestar.datastructures import UploadFile
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.web import app_page, page

from app.modules.resume_builder.errors import Rejected, message
from app.modules.resume_builder.jobs import is_busy
from app.modules.resume_builder.permissions import Permission
from app.modules.resume_builder.presenters import matches as match_presenter
from app.modules.resume_builder.presenters import people as presenter
from app.modules.resume_builder.web import NOTICES, actor, redirect, services

MAX_FILES = 20


async def _list_context(request: Request, query: str = "") -> dict:
    found = services(request)
    people, resumes = await found.people.list(), await found.resumes.list()
    skills = await found.people.skill_names()
    fits = await found.matches.fits()
    wanted = query.strip().casefold()
    shown = [p for p in people
             if any(wanted in text.casefold() for text in (p.name, p.email or "", *skills.get(p.id, [])))]
    file_counts: dict[str, int] = {}
    for resume in resumes:
        if resume.person_id:
            file_counts[resume.person_id] = file_counts.get(resume.person_id, 0) + 1
    waiting = [r for r in resumes if r.status != "ready"]
    # Offered to people with an unread CV, none of which is being read now.
    unread = {r.person_id for r in resumes if r.person_id and not r.is_read}
    readable = unread - {r.person_id for r in resumes if is_busy(r)}
    return {
        "table_data": presenter.people_table(
            shown, skills, {p.id: match_presenter.fit_badges(fits, p.id) for p in shown}, file_counts, readable),
        "uploads": presenter.uploads_table(waiting) if waiting else None, "total": len(people), "query": query,
        "polling": any(is_busy(r) for r in resumes) or await found.matches.rating_busy([r.id for r in resumes]),
    }


async def _region(request: Request, messages: list[tuple[str, str]] = ()) -> Template:
    return page(request, "people_region.html", messages=messages, **await _list_context(request))


async def _person_context(request: Request, person_id: str) -> dict:
    profile = await services(request).people.profile(person_id)
    ratings = await services(request).matches.for_person(person_id)
    fits = await services(request).matches.fits()
    cv_ids = [r.id for r in profile.resumes]
    cv_fits = {r.id: match_presenter.fit_badges(fits, person_id, r.id) for r in profile.resumes if r.is_read}
    return {
        "ratings": match_presenter.person_ratings_table(ratings, profile.resumes),
        "skills": presenter.skill_badges(profile),
        "person": profile.person, "contact": presenter.contact_rows(profile.person),
        "sections": presenter.profile_sections(profile),
        "files": presenter.person_files(profile.person, profile.resumes, cv_fits),
        "unverified": [(r.filename, r.unverified) for r in profile.resumes if r.unverified],
        "polling": (any(is_busy(r) for r in profile.resumes)
                    or await services(request).matches.rating_busy(cv_ids)),
    }


class PeopleController(Controller):
    path = "/people"
    guards = [require(Permission.MANAGE_PEOPLE, "people")]

    @get()
    async def index(self, request: Request, q: str = "", notice: str = "") -> Template:
        return app_page(request, "people.html", "/people", title="People", notice=NOTICES.get(notice), messages=(),
                        max_mb=request.app.state.settings.max_upload_mb, **await _list_context(request, q))

    @get("/table")
    async def table(self, request: Request, q: str = "") -> Template:
        return page(request, "people_region.html", messages=(), **await _list_context(request, q))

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
                await services(request).resumes.upload(actor(request), file.filename, await file.read())
                added += 1
            except Rejected as refused:
                messages.append((f"{file.filename}: {message(refused.code)}", "danger"))
        if added:
            messages.append((f"{added} CV{'s' if added > 1 else ''} uploaded.", "success"))
        return await _region(request, messages)

    @get("/{person_id:str}")
    async def show(self, request: Request, person_id: str, notice: str = "") -> Template:
        context = await _person_context(request, person_id)
        if not request.headers.get("hx-request"):  # the page refreshes itself during background work
            await request.app.state.audit.record(actor(request), "person.view", context["person"].name, "success")
        return app_page(request, "person.html", "/people", title=context["person"].name,
                        notice=NOTICES.get(notice), **context)

    @post("/{person_id:str}/read", status_code=200)
    async def read(self, request: Request, person_id: str) -> Template:
        try:
            person, count = await services(request).people.read_cvs(actor(request), person_id)
        except Rejected as refused:
            return await _region(request, [(message(refused.code), "danger")])
        text = f"Reading {count} CV{'s' if count > 1 else ''} for {person.name}. Skills appear when it finishes."
        return await _region(request, [(text, "success")])

    @post("/{person_id:str}/delete", status_code=200)
    async def remove(self, request: Request, person_id: str) -> Response:
        await services(request).people.delete(actor(request), person_id)
        return redirect("/people?notice=person_deleted")

    @get("/{person_id:str}/files/{resume_id:str}")
    async def original(self, request: Request, person_id: str, resume_id: str) -> Response:
        filename, data = await services(request).resumes.original(actor(request), person_id, resume_id)
        return Response(data, media_type="application/pdf",
                        headers={"content-disposition": f"attachment; filename*=UTF-8''{quote(filename)}"})

    @post("/files/{resume_id:str}/retry", status_code=200)
    async def retry(self, request: Request, resume_id: str) -> Response | Template:
        from_person = (await request.form()).get("back") == "person"
        try:
            resume = await services(request).resumes.retry(actor(request), resume_id)
        except Rejected as refused:
            return await _region(request, [(message(refused.code), "danger")])
        if from_person and resume.person_id:
            return redirect(f"/people/{resume.person_id}?notice=reading")
        return await _region(request)

    @post("/files/{resume_id:str}/delete", status_code=200)
    async def remove_file(self, request: Request, resume_id: str) -> Response | Template:
        from_person = (await request.form()).get("back") == "person"
        resume = await services(request).resumes.delete(actor(request), resume_id)
        if from_person and resume.person_id:
            return redirect(f"/people/{resume.person_id}?notice=file_deleted")
        return await _region(request, [(f"{resume.filename} deleted.", "success")])
