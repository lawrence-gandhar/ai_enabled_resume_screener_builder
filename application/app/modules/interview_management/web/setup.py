"""Web handlers for setting up and opening a requirement's test."""

from ai_kit.errors import Rejected
from litestar import Controller, Request, Response, get, post
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.web import FormData, actor, app_page, page, redirect, refused

from app.modules.interview_management.permissions import Permission
from app.modules.interview_management.presenters import setup as presenter
from app.modules.interview_management.presenters.requirements import PATH as REQUIREMENTS
from app.modules.interview_management.web import NOTICES, services


def _path(requirement_id: str) -> str:
    return f"{REQUIREMENTS}/{requirement_id}/test"


class TestSetupController(Controller):
    path = REQUIREMENTS + "/{requirement_id:str}/test"
    guards = [require(Permission.MANAGE_TESTS, "tests")]

    @get()
    async def index(self, request: Request, requirement_id: str, notice: str = "") -> Template:
        setups = services(request).setups
        requirement = await setups.requirement(requirement_id)
        setup = await setups.get(requirement_id)
        approved = await setups.approved(requirement_id)
        return app_page(
            request, "interview_test.html", REQUIREMENTS, title="Test", summary=requirement.title,
            notice=NOTICES.get(notice), path=_path(requirement_id), badge=presenter.state(setup.is_open),
            is_open=setup.is_open, approved=presenter.approved_text(approved),
            short=setup.question_count if setup.is_open and approved < setup.question_count else 0,
            fields=presenter.fields(presenter.values(setup), {}), errors={})

    @post(status_code=200)
    async def save(self, request: Request, requirement_id: str, data: FormData) -> Response | Template:
        try:
            await services(request).setups.save(actor(request), requirement_id, data)
        except Rejected as refusal:
            return page(request, "interview_test_form.html", path=_path(requirement_id), errors=refusal.errors,
                        fields=presenter.fields(data, refusal.errors))
        return redirect(f"{_path(requirement_id)}?notice=saved")

    @post("/open", status_code=200)
    async def open_test(self, request: Request, requirement_id: str) -> Response | Template:
        try:
            await services(request).setups.open(actor(request), requirement_id)
        except Rejected as refusal:
            return refused(request, refusal.errors["open"])
        return redirect(f"{_path(requirement_id)}?notice=opened")

    @post("/close", status_code=200)
    async def close_test(self, request: Request, requirement_id: str) -> Response:
        await services(request).setups.close(actor(request), requirement_id)
        return redirect(f"{_path(requirement_id)}?notice=closed")
