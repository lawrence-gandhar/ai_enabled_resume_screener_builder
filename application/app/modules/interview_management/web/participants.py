"""Web handlers for participant accounts."""

from ai_kit.errors import Rejected
from litestar import Controller, Request, Response, get, post
from litestar.params import Parameter
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.paging import link, paged
from service_kit.web import FormData, actor, app_page, page, redirect
from ui_kit import CopyText

from app.modules.interview_management.permissions import Permission
from app.modules.interview_management.presenters import participants as presenter
from app.modules.interview_management.presenters.requirements import PATH as REQUIREMENTS
from app.modules.interview_management.web import NOTICES, services

PATH = presenter.PATH


def _panel(request: Request, action: str, heading: str, button: str, fields: list, errors: dict) -> Template:
    return page(request, "interview_participant_panel.html", action=action, heading=heading, button=button,
                fields=fields, errors=errors)


def _password(request: Request, heading: str, username: str, password: str) -> Template:
    """The only page a password is ever on."""
    return page(request, "interview_participant_password.html", heading=heading, username=username,
                password=CopyText(password), done=PATH)


class ParticipantController(Controller):
    path = PATH
    guards = [require(Permission.MANAGE_PARTICIPANTS, "participants")]

    @get()
    async def index(self, request: Request, q: str = "", notice: str = "",
                    number: int = Parameter(query="page", default=1)) -> Template:
        everyone = await services(request).participants.list()
        wanted = q.strip().casefold()
        matching = [p for p in everyone if wanted in p.name.casefold() or wanted in p.username]
        shown, pages = paged(matching, number, link(PATH, q=q))
        empty = "No participants match your search." if everyone else "No participants yet."
        return app_page(request, "interview_participants.html", PATH, title="Participants", query=q,
                        total=len(everyone), table_data=presenter.participants_table(shown, empty), pages=pages,
                        notice=NOTICES.get(notice))

    @get("/new")
    async def new(self, request: Request) -> Template:
        return self._new(request, {}, {})

    @post(status_code=200)
    async def create(self, request: Request, data: FormData) -> Template:
        try:
            row, password = await services(request).participants.create(actor(request), data)
        except Rejected as refusal:
            return self._new(request, data, refusal.errors)
        return _password(request, "Participant added", row.username, password)

    @get("/{participant_id:str}/edit")
    async def edit(self, request: Request, participant_id: str) -> Template:
        row = await services(request).participants.get(participant_id)
        return self._edit(request, row.id, {"name": row.name, "kind": row.kind}, {})

    @post("/{participant_id:str}", status_code=200)
    async def update(self, request: Request, participant_id: str, data: FormData) -> Response | Template:
        try:
            await services(request).participants.update(actor(request), participant_id, data)
        except Rejected as refusal:
            return self._edit(request, participant_id, data, refusal.errors)
        return redirect(f"{PATH}?notice=saved")

    @get("/{participant_id:str}/password")
    async def password(self, request: Request, participant_id: str) -> Template:
        row = await services(request).participants.get(participant_id)
        return self._reset(request, row.id, row.username, {})

    @post("/{participant_id:str}/password", status_code=200)
    async def reset(self, request: Request, participant_id: str, data: FormData) -> Template:
        participants = services(request).participants
        row = await participants.get(participant_id)
        try:
            password = await participants.reset_password(actor(request), row.id, data)
        except Rejected as refusal:
            return self._reset(request, row.id, row.username, refusal.errors)
        return _password(request, "Password reset", row.username, password)

    @post("/{participant_id:str}/disable", status_code=200)
    async def disable(self, request: Request, participant_id: str) -> Response:
        await services(request).participants.set_enabled(actor(request), participant_id, False)
        return redirect(f"{PATH}?notice=disabled")

    @post("/{participant_id:str}/enable", status_code=200)
    async def enable(self, request: Request, participant_id: str) -> Response:
        await services(request).participants.set_enabled(actor(request), participant_id, True)
        return redirect(f"{PATH}?notice=enabled")

    @post("/{participant_id:str}/delete", status_code=200)
    async def remove(self, request: Request, participant_id: str) -> Response:
        await services(request).participants.delete(actor(request), participant_id)
        return redirect(f"{PATH}?notice=deleted")

    def _new(self, request: Request, values: dict, errors: dict) -> Template:
        return _panel(request, PATH, "Add participant", "Add participant",
                      presenter.new_fields(values, errors), errors)

    def _edit(self, request: Request, participant_id: str, values: dict, errors: dict) -> Template:
        return _panel(request, f"{PATH}/{participant_id}", "Edit participant", "Save changes",
                      presenter.details_fields(values, errors), errors)

    def _reset(self, request: Request, participant_id: str, username: str, errors: dict) -> Template:
        return _panel(request, f"{PATH}/{participant_id}/password", f"Reset password for {username}",
                      "Reset password", [presenter.password_field(errors)], errors)


class AssignmentController(Controller):
    path = REQUIREMENTS + "/{requirement_id:str}/participants"
    guards = [require(Permission.MANAGE_PARTICIPANTS, "participants")]

    @get()
    async def index(self, request: Request, requirement_id: str, q: str = "", notice: str = "",
                    number: int = Parameter(query="page", default=1),
                    assigned_number: int = Parameter(query="assigned", default=1)) -> Template:
        found = services(request)
        requirement = await found.assignments.requirement(requirement_id)
        base = f"{REQUIREMENTS}/{requirement_id}/participants"
        assigned = await found.assignments.for_requirement(requirement_id)
        everyone = await found.participants.list()
        wanted = q.strip().casefold()
        matching = [p for p in everyone if wanted in p.name.casefold() or wanted in p.username]
        # Each list keeps the other's page in its own page links.
        choose, pages = paged(matching, number, link(base, q=q, assigned=assigned_number))
        shown, assigned_pages = paged(assigned, assigned_number, link(base, q=q, page=number), "assigned")
        empty = ("No participants match your search." if everyone
                 else "No participants yet. Add them on Participants.")
        return app_page(
            request, "interview_assignments.html", REQUIREMENTS, title="Participants", summary=requirement.title,
            base=base, query=q, notice=NOTICES.get(notice), pages=pages, assigned_pages=assigned_pages,
            table_data=presenter.assigned_table([(p, found.assignments.link(a.id)) for a, p in shown]),
            chooser=presenter.choose_participants(requirement_id, choose, {p.id for _, p in assigned}, empty))

    @post(status_code=200)
    async def save(self, request: Request, requirement_id: str) -> Response:
        form = await request.form()
        await services(request).assignments.set_for_requirement(
            actor(request), requirement_id, form.getall("shown", []), form.getall("ids", []))
        return redirect(f"{REQUIREMENTS}/{requirement_id}/participants?notice=assigned")
