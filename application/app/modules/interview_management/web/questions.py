"""Web handlers for writing and reviewing a requirement's questions."""

from ai_kit.errors import Rejected
from ai_kit.jobs import is_busy
from litestar import Controller, Request, Response, get, post
from litestar.params import Parameter
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.paging import link, paged
from service_kit.web import FormData, actor, app_page, page, redirect

from app.modules.interview_management.errors import message
from app.modules.interview_management.permissions import Permission
from app.modules.interview_management.presenters import questions as presenter
from app.modules.interview_management.presenters.requirements import PATH as REQUIREMENTS
from app.modules.interview_management.questions.service import STATUSES
from app.modules.interview_management.web import NOTICES, services


def _path(requirement_id: str) -> str:
    return f"{REQUIREMENTS}/{requirement_id}/questions"


def _shown(status: str, number: str | int) -> tuple[str, int]:
    """A status and page asked for, made safe."""
    return status if status in STATUSES else "draft", int(number) if str(number).isdigit() else 1


async def _context(request: Request, requirement_id: str, status: str, number: int) -> dict:
    questions = services(request).questions
    path = _path(requirement_id)
    run = await questions.latest_run(requirement_id)
    shown, pages = paged(await questions.list(requirement_id, status), number, link(path, status=status))
    back = {"status": status, "page": str(pages.current)}
    return {
        "path": path, "status": status, "pages": pages, "counts": await questions.counts(requirement_id),
        "cards": [presenter.card(path, question, back) for question in shown],
        "summary": presenter.run_summary(run), "polling": run is not None and is_busy(run),
        "refresh": link(f"{path}/region", status=status, page=pages.current),
    }


async def _region(request: Request, requirement_id: str, status: str = "draft", number: int | str = 1,
                  messages: list[tuple[str, str]] = ()) -> Template:
    status, number = _shown(status, number)
    return page(request, "interview_questions_region.html", messages=messages,
                **await _context(request, requirement_id, status, number))


class QuestionController(Controller):
    path = REQUIREMENTS + "/{requirement_id:str}/questions"
    guards = [require(Permission.MANAGE_QUESTIONS, "questions")]

    @get()
    async def index(self, request: Request, requirement_id: str, status: str = "draft", notice: str = "",
                    number: int = Parameter(query="page", default=1)) -> Template:
        requirement = await services(request).questions.requirement(requirement_id)
        status, number = _shown(status, number)
        return app_page(request, "interview_questions.html", REQUIREMENTS, title="Questions",
                        summary_line=requirement.title, notice=NOTICES.get(notice), messages=(),
                        count=presenter.count_field(), **await _context(request, requirement_id, status, number))

    @get("/region")
    async def region(self, request: Request, requirement_id: str, status: str = "draft",
                     number: int = Parameter(query="page", default=1)) -> Template:
        await services(request).questions.requirement(requirement_id)
        return await _region(request, requirement_id, status, number)

    @post("/generate", status_code=200)
    async def generate(self, request: Request, requirement_id: str, data: FormData) -> Template:
        try:
            await services(request).questions.start(actor(request), requirement_id, data.get("count", ""))
        except Rejected as refusal:
            return await _region(request, requirement_id, messages=[(message(refusal.code), "danger")])
        return await _region(request, requirement_id)

    @get("/{question_id:str}/edit")
    async def edit(self, request: Request, requirement_id: str, question_id: str, status: str = "draft",
                   number: int = Parameter(query="page", default=1)) -> Template:
        question = await services(request).questions.get(requirement_id, question_id)
        return self._panel(request, requirement_id, question_id, presenter.edit_values(question), {},
                           *_shown(status, number))

    @post("/{question_id:str}", status_code=200)
    async def save(self, request: Request, requirement_id: str, question_id: str,
                   data: FormData) -> Response | Template:
        status, number = _shown(data.get("status", ""), data.get("page", "1"))
        try:
            await services(request).questions.edit(actor(request), requirement_id, question_id, data)
        except Rejected as refusal:
            return self._panel(request, requirement_id, question_id, data, refusal.errors, status, number)
        return redirect(link(_path(requirement_id), status=status, page=number, notice="saved")
                        if number > 1 else f"{_path(requirement_id)}?status={status}&notice=saved")

    @post("/{question_id:str}/approve", status_code=200)
    async def approve(self, request: Request, requirement_id: str, question_id: str,
                      data: FormData) -> Template:
        await services(request).questions.approve(actor(request), requirement_id, question_id)
        return await _region(request, requirement_id, data.get("status", ""), data.get("page", "1"))

    @post("/{question_id:str}/reject", status_code=200)
    async def reject(self, request: Request, requirement_id: str, question_id: str, data: FormData) -> Template:
        await services(request).questions.reject(actor(request), requirement_id, question_id)
        return await _region(request, requirement_id, data.get("status", ""), data.get("page", "1"))

    def _panel(self, request: Request, requirement_id: str, question_id: str, values: dict, errors: dict,
               status: str, number: int) -> Template:
        return page(request, "interview_question_panel.html", action=f"{_path(requirement_id)}/{question_id}",
                    errors=errors, fields=presenter.edit_fields(values, errors), status=status, number=number)
