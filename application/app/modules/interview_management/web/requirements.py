"""Web handlers for choosing the documents behind each requirement."""

from litestar import Controller, Request, Response, get, post
from litestar.params import Parameter
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.paging import link, paged
from service_kit.web import actor, app_page, redirect

from app.modules.interview_management.permissions import Permission
from app.modules.interview_management.presenters import requirements as presenter
from app.modules.interview_management.web import NOTICES, services

PATH = presenter.PATH


class InterviewController(Controller):
    path = PATH
    guards = [require(Permission.MANAGE_DOCUMENTS, "documents")]

    @get()
    async def index(self, request: Request, q: str = "",
                    number: int = Parameter(query="page", default=1)) -> Template:
        found = services(request)
        everything = await found.links.requirements()
        wanted = q.strip().casefold()
        shown, pages = paged([r for r in everything if wanted in r.title.casefold()], number, link(PATH, q=q))
        ready = {d.id for d in await found.documents.list()
                 if d.status == "ready" and not found.documents.needs_vectors(d)}
        empty = ("No requirements match your search." if everything
                 else "No requirements yet. Add one on Requirements.")
        table = presenter.requirements_table(shown, await found.links.by_requirement(), ready,
                                             await found.questions.approved_counts(),
                                             await found.assignments.counts(), await found.setups.states(),
                                             empty)
        return app_page(request, "interview_requirements.html", PATH, title="Interviews", table_data=table,
                        total=len(everything), query=q, pages=pages)

    @get("/{requirement_id:str}")
    async def choose(self, request: Request, requirement_id: str, q: str = "",
                     number: int = Parameter(query="page", default=1), notice: str = "") -> Template:
        found = services(request)
        requirement = await found.links.requirement(requirement_id)
        everything = await found.documents.list()
        wanted = q.strip().casefold()
        base = f"{PATH}/{requirement_id}"
        shown, pages = paged([d for d in everything if wanted in d.filename.casefold()], number, link(base, q=q))
        linked = (await found.links.by_requirement()).get(requirement_id, set())
        empty = ("No documents match your search." if everything
                 else "No documents yet. Upload them on Documents.")
        chooser = presenter.choose_documents(requirement_id, shown, linked, found.documents.needs_vectors, empty)
        return app_page(request, "interview_choose.html", PATH, title="Choose documents", notice=NOTICES.get(notice),
                        summary=requirement.title, back=PATH, back_label="All interviews", search_action=base,
                        search_hint="Search by file name", card_title="Documents", query=q, pages=pages,
                        chooser=chooser, next_href=f"{base}/questions", next_label="Questions")

    @post("/{requirement_id:str}/documents", status_code=200)
    async def save(self, request: Request, requirement_id: str) -> Response:
        form = await request.form()
        await services(request).links.set_for_requirement(
            actor(request), requirement_id, form.getall("shown", []), form.getall("ids", []))
        return redirect(f"{PATH}/{requirement_id}?notice=linked")
