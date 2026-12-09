"""The staff pages. A staff member reaches their own attempts and the materials the Admin released."""

from ai_kit.errors import Rejected
from litestar import Controller, Request, Response, get, post
from litestar.response import Redirect, Template
from service_kit.auth.guards import LoginRequired, require
from service_kit.web import FormData, app_page, pdf_response
from ui_kit import Countdown

from app.modules.staff_learning.permissions import Permission
from app.modules.staff_learning.presenters import dashboard, materials, review, tests
from app.modules.staff_learning.services import Services

PATH = "/staff"
NOT_OPEN = "This test is not open right now."
CHOICES = {"0", "1", "2", "3"}


def services(request: Request) -> Services:
    return request.app.state.learning


async def _me(request: Request) -> str:
    """The signed-in staff member's participant ID; anything else must sign in again."""
    found = await services(request).exams.participant_id(request.session.get("user"))
    if found is None:
        raise LoginRequired
    return found


def _missing(request: Request, active: str = PATH) -> Template:
    return app_page(request, "staff_missing.html", active, title="Not found", status_code=404)


class StaffController(Controller):
    path = PATH
    guards = [require(Permission.USE_LEARNING, "learning")]

    @get()
    async def home(self, request: Request) -> Template:
        found, me = services(request), await _me(request)
        return app_page(request, "staff_dashboard.html", PATH, title="Dashboard",
                        tiles=dashboard.tiles(await found.progress.summary(me)),
                        cards=dashboard.cards(await found.progress.by_requirement(me)))

    @get("/tests")
    async def tests(self, request: Request) -> Template:
        return await self._tests(request)

    async def _tests(self, request: Request, notice: str = "") -> Template:
        found, me = services(request), await _me(request)
        rows = tests.test_rows(await found.exams.running_tests(), await found.exams.assigned(me),
                               await found.exams.attempts(me))
        return app_page(request, "staff_tests.html", f"{PATH}/tests", title="Tests", rows=rows, notice=notice)

    @post("/tests/{requirement_id:str}/start")
    async def start(self, request: Request, requirement_id: str) -> Redirect | Template:
        found, me = services(request), await _me(request)
        try:
            attempt = await found.exams.start(me, requirement_id)
        except Rejected:
            return await self._tests(request, NOT_OPEN)
        return Redirect(f"{PATH}/attempts/{attempt.id}", status_code=303)

    @get("/attempts/{attempt_id:str}")
    async def attempt(self, request: Request, attempt_id: str) -> Redirect | Template:
        found, me = services(request), await _me(request)
        view = await found.exams.attempt(me, attempt_id)
        if view is None:
            return _missing(request, f"{PATH}/tests")
        base = f"{PATH}/attempts/{attempt_id}"
        if view.status != "open":
            return Redirect(f"{base}/result", status_code=303)
        rows = await found.exams.questions(me, attempt_id) or []
        return app_page(request, "staff_take.html", f"{PATH}/tests", title=view.title, submit=f"{base}/submit",
                        questions=review.quiz(rows, f"{base}/answer"), timer=Countdown(view.seconds_left, "quiz", f"{base}/time"))

    @get("/attempts/{attempt_id:str}/time")
    async def time_left(self, request: Request, attempt_id: str) -> Response:
        """The countdown's source of truth, as on the candidate portal."""
        view = await services(request).exams.attempt(await _me(request), attempt_id)
        if view is None:
            return Response(None, status_code=404)
        return Response({"seconds": view.seconds_left})

    @post("/attempts/{attempt_id:str}/answer", status_code=200)  # replies 204, 404 or 409
    async def answer(self, request: Request, attempt_id: str, data: FormData) -> Response:
        found, me = services(request), await _me(request)
        if await found.exams.attempt(me, attempt_id) is None:
            return Response(None, status_code=404)
        option = str(data.get("option", ""))
        saved = option in CHOICES and await found.exams.save_answer(
            me, attempt_id, str(data.get("question", "")), int(option))
        return Response(None, status_code=204 if saved else 409)

    @post("/attempts/{attempt_id:str}/submit")
    async def submit(self, request: Request, attempt_id: str, data: FormData) -> Redirect | Template:
        found, me = services(request), await _me(request)
        choices = {name[2:]: int(value) for name, value in data.items()
                   if name.startswith("q_") and value in CHOICES}
        if await found.exams.submit(me, attempt_id, choices, str(data.get("violation", ""))) is None:
            return _missing(request, f"{PATH}/tests")
        return Redirect(f"{PATH}/attempts/{attempt_id}/result", status_code=303)

    @get("/attempts/{attempt_id:str}/result")
    async def result(self, request: Request, attempt_id: str) -> Redirect | Template:
        found, me = services(request), await _me(request)
        view = await found.exams.attempt(me, attempt_id)
        if view is None:
            return _missing(request, f"{PATH}/results")
        if view.status == "open":
            return Redirect(f"{PATH}/attempts/{attempt_id}", status_code=303)
        items = await found.exams.review(me, attempt_id)
        if items is None:
            return _missing(request, f"{PATH}/results")
        return app_page(request, "staff_result.html", f"{PATH}/results", title=view.title,
                        summary=f"Attempt {view.number}", timed_out=view.status == "expired",
                        tiles=tests.result_tiles(view), reviewed=review.review(items))

    @get("/results")
    async def results(self, request: Request) -> Template:
        found, me = services(request), await _me(request)
        return app_page(request, "staff_results.html", f"{PATH}/results", title="My results",
                        table_data=tests.results_table(await found.exams.attempts(me)))

    @get("/materials")
    async def materials(self, request: Request) -> Template:
        found = services(request)
        await _me(request)
        shelves = []
        for requirement in await found.requirements.list():
            if documents := await found.materials.visible(requirement.id):
                shelves.append(materials.shelf(requirement.title, requirement.id, documents))
        return app_page(request, "staff_materials.html", "/academy/resources", title="Study materials",
                        shelves=shelves)

    @get("/materials/{document_id:str}")
    async def download(self, request: Request, document_id: str) -> Response:
        found = services(request)
        await _me(request)
        file = await found.materials.download(document_id)
        if file is None:
            return Response(None, status_code=404)
        return pdf_response(*file)


PAGES = [StaffController]
