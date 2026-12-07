"""The Admin's pages: study materials and staff progress."""

from litestar import Controller, Request, Response, get, post
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.errors import AppError, ErrorCode
from service_kit.web import actor, app_page, redirect

from app.modules.staff_learning.permissions import Permission
from app.modules.staff_learning.presenters import admin as present
from app.modules.staff_learning.presenters import dashboard
from app.modules.staff_learning.services import Services
from app.modules.staff_learning.web.staff import services

GUARD = [require(Permission.MANAGE_LEARNING, "learning")]


def _not_found(text: str) -> AppError:
    return AppError(ErrorCode.NOT_FOUND, text, 404)


async def _library(found: Services):
    """Every document linked to a test, and the IDs staff may see."""
    requirements = await found.requirements.list()
    documents = {d.id: d for r in requirements for d in await found.exams.documents([r.id])}
    shown = {d.id for r in requirements for d in await found.materials.visible(r.id)}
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
                        cards=present.cards(await found.progress.by_requirement(participant_id),
                                            f"{present.STAFF}/{participant_id}"),
                        growth_tiles=present.growth_tiles(growth), monthly=present.monthly_table(growth),
                        attempts=present.attempts_table(await found.exams.attempts(participant_id)),
                        courses=await found.learning.courses_of(participant_id))


PAGES = [MaterialController, StaffProgressController]
