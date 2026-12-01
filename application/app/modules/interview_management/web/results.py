"""Web handlers for the Admin's view of every attempt."""

from ai_kit.errors import Rejected
from litestar import Controller, Request, Response, get, post
from litestar.params import Parameter
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.paging import link, paged
from service_kit.web import actor, app_page, redirect, refused, when

from app.modules.interview_management.models import Participant
from app.modules.interview_management.permissions import Permission
from app.modules.interview_management.presenters import results as presenter
from app.modules.interview_management.web import NOTICES, services

PATH = presenter.PATH
NOT_LATEST = "Only the latest finished attempt can be given another."


class ResultController(Controller):
    path = PATH
    guards = [require(Permission.MANAGE_TESTS, "results")]

    @get()
    async def index(self, request: Request, q: str = "",
                    number: int = Parameter(query="page", default=1)) -> Template:
        found = services(request)
        people = {p.id: p for p in await found.participants.list()}
        everything = [(a, people[a.participant_id]) for a in await found.attempts.everything()
                      if a.participant_id in people]
        wanted = q.strip().casefold()
        matching = [(a, p) for a, p in everything
                    if any(wanted in text.casefold() for text in (p.name, p.username, a.requirement_title))]
        shown, pages = paged(matching, number, link(PATH, q=q))
        empty = "No results match your search." if everything else "No tests taken yet."
        table = presenter.results_table([(a, p, found.attempts.time_taken(a)) for a, p in shown], empty)
        return app_page(request, "interview_results.html", PATH, title="Results", query=q, total=len(everything),
                        table_data=table, pages=pages)

    @get("/{attempt_id:str}")
    async def one(self, request: Request, attempt_id: str, notice: str = "") -> Template:
        found = services(request)
        attempt = await found.attempts.get(attempt_id)
        participant = await found.repository.get(Participant, attempt.participant_id)
        latest = await found.attempts.latest(attempt.participant_id, attempt.requirement_id)
        summary = (f"{participant.name} ({participant.username}) · {attempt.requirement_title} · "
                   f"Attempt {attempt.number} · Started {when(attempt.created_at)}")
        return app_page(
            request, "interview_result.html", PATH, title="Result", summary=summary, notice=NOTICES.get(notice),
            tiles=presenter.tiles(attempt, found.attempts.time_taken(attempt)),
            answers=presenter.answers(await found.attempts.questions(attempt.id)),
            allowed=attempt.retake_allowed and latest.id == attempt.id,
            retake=f"{PATH}/{attempt.id}/retake"
            if latest.id == attempt.id and attempt.status != "open" and not attempt.retake_allowed else "")

    @post("/{attempt_id:str}/retake", status_code=200)
    async def allow(self, request: Request, attempt_id: str) -> Response | Template:
        try:
            await services(request).attempts.allow_retake(actor(request), attempt_id)
        except Rejected:
            return refused(request, NOT_LATEST)
        return redirect(f"{PATH}/{attempt_id}?notice=retake")
