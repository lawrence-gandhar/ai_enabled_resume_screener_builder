"""The Admin's pages: domains, study materials and staff progress."""

from ai_kit.errors import Rejected
from litestar import Controller, Request, Response, get, post
from litestar.response import Redirect, Template
from service_kit.auth.guards import require
from service_kit.errors import AppError, ErrorCode
from service_kit.web import FormData, actor, app_page, redirect, refused

from app.modules.staff_learning.domains.service import REQUIREMENT, SUBJECT, Domain
from app.modules.staff_learning.permissions import Permission
from app.modules.staff_learning.presenters import admin as present
from app.modules.staff_learning.presenters import dashboard
from app.modules.staff_learning.services import Services
from app.modules.staff_learning.web.staff import services

GUARD = [require(Permission.MANAGE_LEARNING, "learning")]


def _not_found(text: str) -> AppError:
    return AppError(ErrorCode.NOT_FOUND, text, 404)


async def _subject(request: Request, key: str) -> Domain:
    found = await services(request).domains.find(key)
    if found is None or found.kind != SUBJECT:
        raise _not_found("That domain no longer exists")
    return found


class DomainController(Controller):
    path = present.DOMAINS
    guards = GUARD

    @get()
    async def index(self, request: Request) -> Template:
        return await self._index(request, {}, {})

    async def _index(self, request: Request, values: dict, errors: dict) -> Template:
        everything = await services(request).domains.all()
        return app_page(request, "learning_domains.html", present.DOMAINS, title="Domains",
                        fields=present.domain_fields(values, errors), errors=errors,
                        table_data=present.domains_table(everything))

    @post(status_code=303)
    async def create(self, request: Request, data: FormData) -> Redirect | Template:
        try:
            made = await services(request).domains.create(actor(request), data)
        except Rejected as refusal:
            return await self._index(request, data, refusal.errors)
        return Redirect(f"{present.DOMAINS}/{made.key}", status_code=303)

    @get("/{key:str}")
    async def show(self, request: Request, key: str) -> Template:
        domain = await _subject(request, key)
        return await self._show(request, domain, {"name": domain.name, "description": domain.description}, {})

    async def _show(self, request: Request, domain: Domain, values: dict, errors: dict) -> Template:
        requirements = [d for d in await services(request).domains.all() if d.kind == REQUIREMENT]
        return app_page(request, "learning_domain.html", present.DOMAINS, title=domain.name,
                        summary="Rename this subject and choose the tests under it.", key=domain.key,
                        fields=present.domain_fields(values, errors), errors=errors,
                        chooser=present.tests_list(domain, requirements))

    @post("/{key:str}", status_code=303)
    async def rename(self, request: Request, key: str, data: FormData) -> Redirect | Template:
        try:
            await services(request).domains.rename(actor(request), key, data)
        except Rejected as refusal:
            return await self._show(request, await _subject(request, key), data, refusal.errors)
        return Redirect(f"{present.DOMAINS}/{key}", status_code=303)

    @post("/{key:str}/delete", status_code=200)
    async def remove(self, request: Request, key: str) -> Response:
        await services(request).domains.delete(actor(request), key)
        return redirect(present.DOMAINS)

    @post("/{key:str}/tests", status_code=200)
    async def tests(self, request: Request, key: str) -> Response | Template:
        form = await request.form()
        try:
            await services(request).domains.set_tests(actor(request), key, form.getall("ids", []))
        except Rejected as refusal:
            return refused(request, refusal.errors["tests"])
        return redirect(f"{present.DOMAINS}/{key}")


async def _library(found: Services):
    """Every document linked to a test, and the IDs staff may see."""
    requirements = [d for d in await found.domains.all() if d.kind == REQUIREMENT]
    documents = {d.id: d for r in requirements for d in await found.exams.documents(r.requirement_ids)}
    shown = {d.id for r in requirements for d in await found.materials.visible(r.key)}
    return sorted(documents.values(), key=lambda d: (d.name.casefold(), d.id)), shown


class MaterialController(Controller):
    path = present.MATERIALS
    guards = GUARD

    @get()
    async def index(self, request: Request) -> Template:
        documents, shown = await _library(services(request))
        return app_page(request, "learning_materials.html", present.MATERIALS, title="Study materials",
                        chooser=present.materials_list(documents, shown))

    @post(status_code=200)
    async def save(self, request: Request) -> Response:
        form = await request.form()
        documents, _ = await _library(services(request))
        known = {d.id for d in documents}
        await services(request).materials.set_visible(
            actor(request), [i for i in form.getall("ids", []) if i in known])
        return redirect(present.MATERIALS)


class StaffProgressController(Controller):
    path = present.STAFF
    guards = GUARD

    @get()
    async def index(self, request: Request) -> Template:
        found = services(request)
        rows = [(pid, name, await found.progress.summary(pid), await found.progress.growth(pid))
                for pid, name in await found.exams.staff_members()]
        return app_page(request, "learning_staff.html", present.STAFF, title="Staff progress",
                        table_data=present.staff_table(rows))

    @get("/{participant_id:str}")
    async def person(self, request: Request, participant_id: str) -> Template:
        found = services(request)
        names = dict(await found.exams.staff_members())
        if participant_id not in names:
            raise _not_found("That staff member no longer exists")
        growth = await found.progress.growth(participant_id)
        return app_page(request, "learning_person.html", present.STAFF, title=names[participant_id],
                        summary="What this person sees, and how they are growing.",
                        tiles=dashboard.tiles(await found.progress.summary(participant_id)),
                        cards=present.cards(await found.progress.by_domain(participant_id),
                                            f"{present.STAFF}/{participant_id}"),
                        growth_tiles=present.growth_tiles(growth), monthly=present.monthly_table(growth),
                        attempts=present.attempts_table(await found.exams.attempts(participant_id)),
                        courses=await found.learning.courses_of(participant_id))


PAGES = [DomainController, MaterialController, StaffProgressController]
