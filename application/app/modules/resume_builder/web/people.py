"""Web handlers for people and the CVs uploaded for them."""

import json
from urllib.parse import quote

from ai_kit.errors import Rejected
from ai_kit.files import MAX_FILES, upload_hint
from ai_kit.jobs import is_busy
from litestar import Controller, Request, Response, get, post
from litestar.datastructures import UploadFile
from litestar.params import Parameter
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.errors import AppError, ErrorCode
from service_kit.paging import link, paged
from service_kit.web import actor, app_page, page, redirect, refused, when

from app.modules.resume_builder.errors import message
from app.modules.resume_builder.models import Resume
from app.modules.resume_builder.people.iems import IemsError
from app.modules.resume_builder.people.models import Person
from app.modules.resume_builder.permissions import Permission
from app.modules.resume_builder.presenters import batches as batch_presenter
from app.modules.resume_builder.presenters import matches as match_presenter
from app.modules.resume_builder.presenters import people as presenter
from app.modules.resume_builder.web import NOTICES, services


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
    batch = await found.batches.current("analyze")
    reading = [r for r in resumes if is_busy(r)]
    pending = [r for r in resumes if not r.is_read and not is_busy(r)]
    return {
        "table_data": presenter.people_table(
            shown, skills, {p.id: match_presenter.fit_badges(fits, p.id) for p in shown}, file_counts),
        "uploads": presenter.uploads_table(reading) if reading else None,
        "pending": presenter.pending_list(pending) if pending else None, "total": len(people), "query": query,
        "batch": batch_presenter.batch_progress(batch, "/people", await found.batches.activity(batch.id) if batch else []),
        "polling": any(is_busy(r) for r in resumes) or await found.matches.rating_busy([r.id for r in resumes]),
    }


async def _region(request: Request, messages: list[tuple[str, str]] = ()) -> Template:
    return page(request, "people_region.html", messages=messages, **await _list_context(request))


async def _person_context(request: Request, person_id: str, number: int = 1) -> dict:
    profile = await services(request).people.profile(person_id)
    ratings = match_presenter.fits_first(await services(request).matches.for_person(person_id))
    kept = await services(request).people.iems_profile(person_id)
    rating_total = len(ratings)
    ratings, pages = paged(ratings, number, f"/people/{person_id}")
    fits = await services(request).matches.fits()
    cv_ids = [r.id for r in profile.resumes]
    cv_fits = {r.id: match_presenter.fit_badges(fits, person_id, r.id) for r in profile.resumes if r.is_read}
    return {
        "ratings": match_presenter.person_ratings_table(
            ratings, profile.resumes, await services(request).matches.pairs_of(cv_ids), person_id),
        "pages": pages,
        "photo_version": services(request).people.photo_version(person_id),
        "iems_at": when(kept.fetched_at) if kept else "",
        "skills": presenter.skill_badges(profile),
        "skill_count": sum(1 for row in profile.items["skill"] if not row.hidden),
        "cv_count": len(profile.resumes), "rating_count": rating_total,
        "person": profile.person, "contact": presenter.contact_rows(profile.person),
        "sections": presenter.profile_sections(profile),
        "files": presenter.person_files(profile.person, profile.resumes, cv_fits),
        "unverified": [(r.filename, r.unverified) for r in profile.resumes if r.unverified],
        "polling": (any(is_busy(r) for r in profile.resumes)
                    or await services(request).matches.rating_busy(cv_ids)),
    }


async def _analyzed_cv(request: Request, person_id: str, resume_id: str) -> tuple[Person, Resume]:
    """An analyzed CV, only through the person it belongs to."""
    person = await services(request).people.get(person_id)
    resume = await services(request).resumes.get(resume_id)
    if resume.person_id != person_id or not resume.is_read:
        raise AppError(ErrorCode.NOT_FOUND, "That CV cannot be rated", 404)
    return person, resume


class PeopleController(Controller):
    path = "/people"
    guards = [require(Permission.MANAGE_PEOPLE, "people")]

    @get()
    async def index(self, request: Request, q: str = "", notice: str = "") -> Template:
        return app_page(request, "people.html", "/people", title="People", notice=NOTICES.get(notice), messages=(),
                        upload_hint=upload_hint(request.app.state.live.current().max_upload_mb), **await _list_context(request, q))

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
            messages.append((f"{added} CV{'s' if added > 1 else ''} uploaded. Tick them and press Analyze.", "success"))
        return await _region(request, messages)

    @get("/{person_id:str}")
    async def show(self, request: Request, person_id: str, notice: str = "",
                   number: int = Parameter(query="page", default=1)) -> Template:
        context = await _person_context(request, person_id, number)
        if not request.headers.get("hx-request"):  # the page refreshes itself during background work
            await request.app.state.audit.record(actor(request), "person.view", context["person"].name, "success")
        return app_page(request, "person.html", "/people", title=context["person"].name,
                        notice=NOTICES.get(notice), **context)

    @post("/analyze", status_code=200)
    async def analyze(self, request: Request) -> Response | Template:
        form = await request.form()
        resumes = services(request).resumes
        if form.get("all"):
            ids = [r.id for r in await resumes.list() if not r.is_read and not is_busy(r)]
        else:
            ids = form.getall("ids", [])
        if not ids:
            return await _region(request, [("Tick at least one CV.", "danger")])
        queued = await services(request).batches.start_analyze(actor(request), ids)
        person_id = form.get("back")
        if person_id and queued:
            await services(request).people.get(person_id)
            return redirect(f"/people/{person_id}?notice=reading")
        if not queued:
            nothing = "Nothing to analyze: those CVs are analyzed, being analyzed or deleted."
            return await _region(request, [(nothing, "warning")])
        return await _region(request, [(f"Analyzing {queued} CV{'s' if queued > 1 else ''}.", "success")])

    @get("/{person_id:str}/cv/{resume_id:str}/choose", guards=[require(Permission.RUN_MATCHES, "matches")])
    async def choose(self, request: Request, person_id: str, resume_id: str, q: str = "",
                     number: int = Parameter(query="page", default=1)) -> Template:
        person, resume = await _analyzed_cv(request, person_id, resume_id)
        base = link(f"/people/{person_id}/cv/{resume_id}/choose", q=q)
        suggestions, pages = paged(await services(request).matches.choices_for_cv(resume_id, q), number, base)
        return app_page(request, "choose.html", "/people", title="Choose requirements", person=person,
                        resume=resume, query=q, pages=pages,
                        chooser=match_presenter.choose_requirements(person_id, resume_id, suggestions))

    @post("/{person_id:str}/cv/{resume_id:str}/choose", status_code=200,
          guards=[require(Permission.RUN_MATCHES, "matches")])
    async def rate_cv(self, request: Request, person_id: str, resume_id: str) -> Response | Template:
        await _analyzed_cv(request, person_id, resume_id)
        ids = (await request.form()).getall("ids", [])
        if not ids:
            return refused(request, "Tick at least one requirement.")
        accepted, _ = await services(request).batches.start_rate(
            actor(request), [(requirement_id, resume_id) for requirement_id in ids])
        if not accepted:
            return refused(request, "Nothing to rate: those requirements are deleted.")
        return redirect(f"/people/{person_id}?notice=rating")

    @post("/{person_id:str}/fetch-profile", status_code=200, guards=[require(Permission.MANAGE_PEOPLE, "people")])
    async def fetch_profile(self, request: Request, person_id: str) -> Response | Template:
        """Fill this person's profile from IEMS, by their email."""
        try:
            fetched = await services(request).people.fetch_profile(actor(request), person_id)
        except IemsError as failed:
            return refused(request, message(failed.code))
        return redirect(f"/people/{person_id}?notice=" + ("iems_fetched_no_photo" if fetched.photo == "failed" else "iems_fetched"))

    @get("/{person_id:str}/iems")
    async def iems_json(self, request: Request, person_id: str) -> Response:
        """The whole profile IEMS last sent, as it was kept."""
        kept = await services(request).people.iems_profile(person_id)
        if kept is None:
            raise AppError(ErrorCode.NOT_FOUND, "Nothing was fetched from IEMS for this person", 404)
        return Response(json.dumps(kept.data, indent=2, ensure_ascii=False), media_type="application/json",
                        headers={"cache-control": "no-store"})

    @get("/{person_id:str}/photo")
    async def photo(self, request: Request, person_id: str) -> Response:
        found = services(request).people.photo(person_id)
        if found is None:
            raise AppError(ErrorCode.NOT_FOUND, "No photo", 404)
        data, media_type = found
        return Response(data, media_type=media_type, headers={"cache-control": "private, max-age=300"})

    @post("/{person_id:str}/delete", status_code=200)
    async def remove(self, request: Request, person_id: str) -> Response:
        await services(request).people.delete(actor(request), person_id)
        return redirect("/people?notice=person_deleted")

    @get("/{person_id:str}/files/{resume_id:str}")
    async def original(self, request: Request, person_id: str, resume_id: str) -> Response:
        filename, data = await services(request).resumes.original(actor(request), person_id, resume_id)
        return Response(data, media_type="application/pdf",
                        headers={"content-disposition": f"attachment; filename*=UTF-8''{quote(filename)}"})

    @post("/files/{resume_id:str}/delete", status_code=200)
    async def remove_file(self, request: Request, resume_id: str) -> Response | Template:
        from_person = (await request.form()).get("back") == "person"
        resume = await services(request).resumes.delete(actor(request), resume_id)
        if from_person and resume.person_id:
            return redirect(f"/people/{resume.person_id}?notice=file_deleted")
        return await _region(request, [(f"{resume.filename} deleted.", "success")])
