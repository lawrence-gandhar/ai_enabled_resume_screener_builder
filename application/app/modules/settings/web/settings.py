"""Web handlers for the Settings page: save a draft, test it, and reload it."""

import os

from ai_kit.errors import Rejected
from litestar import Controller, Request, Response, get, post
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.web import FormData, actor, app_page, page, redirect, refused

from app.modules.settings import presenter
from app.modules.settings.errors import message
from app.modules.settings.permissions import Permission
from app.modules.settings.web import live, service


def _told(request: Request, text: str) -> Template:
    """A success message only; the page stays as it is."""
    response = page(request, "messages.html", messages=[(text, "success")])
    response.headers["HX-Reswap"] = "none"
    return response


class SettingsController(Controller):
    path = presenter.PATH
    guards = [require(Permission.MANAGE_SETTINGS, "settings")]

    @get()
    async def index(self, request: Request, notice: str = "") -> Template:
        draft, status = await service(request).draft(), await service(request).status()
        return app_page(
            request, "settings.html", presenter.PATH, title="Settings", notice=presenter.NOTICES.get(notice),
            env_note=presenter.env_note(status), in_force=presenter.in_force(status), pending=status.pending,
            vectorize=presenter.vectorize(status, notice), listens_on=presenter.listens_on(os.environ),
            **presenter.form(draft))

    @post(status_code=200)
    async def save(self, request: Request, data: FormData) -> Response | Template:
        try:
            await service(request).save(actor(request), data)
        except Rejected as refusal:
            draft = await service(request).draft()
            return page(request, "settings_form.html", listens_on=presenter.listens_on(os.environ),
                        **presenter.form(draft, data, refusal.errors))
        return redirect(f"{presenter.PATH}?notice=saved")

    @post("/test", status_code=200)
    async def check(self, request: Request) -> Template:
        code = await service(request).test(actor(request))
        return refused(request, message(code)) if code else _told(request, presenter.TESTED)

    @post("/reload", status_code=200)
    async def reload(self, request: Request) -> Response | Template:
        anyway = bool((await request.form()).get("anyway"))
        embedding_changes = (await service(request).status()).embed_model_changed
        try:
            await service(request).reload(actor(request), anyway=anyway)
        except Rejected as refusal:
            return page(request, "settings_reload.html", path=presenter.PATH,
                        problem=message(refusal.errors["reload"]), offer_anyway=refusal.code == "test_failed")
        await live(request).refresh()  # this process applies it now; others on their next read
        notice = "reloaded_embedding" if embedding_changes else "reloaded"
        return redirect(f"{presenter.PATH}?notice={notice}")
