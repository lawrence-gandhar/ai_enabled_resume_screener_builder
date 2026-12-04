"""The staff's Resources pages: add, link, edit, share, delete and download."""

from ai_kit.errors import Rejected
from ai_kit.files import upload_hint
from litestar import Controller, Request, get, post
from litestar.datastructures import UploadFile
from litestar.response import Redirect, Response, Template
from service_kit.auth.guards import require
from service_kit.errors import AppError, ErrorCode
from service_kit.web import app_page, pdf_response

from app.modules.academy.errors import message
from app.modules.academy.permissions import Permission
from app.modules.academy.presenters import resources as present
from app.modules.academy.services import Services
from app.modules.academy.web.staff import RESOURCES

PATH = present.PATH
SUBTITLE, EMPTY = RESOURCES.subtitle, RESOURCES.empty


def services(request: Request) -> Services:
    return request.app.state.academy


async def _me(request: Request) -> str | None:
    """The signed-in staff member's participant ID; the Admin has none."""
    return await services(request).exams.participant_id(request.session.get("user"))


async def _who(request: Request, me: str | None) -> str:
    """The audit label: the staff member's name, or the participant ID."""
    names = dict(await services(request).exams.staff_members())
    return names.get(me, me or request.session["user"])


def _not_found() -> AppError:
    return AppError(ErrorCode.NOT_FOUND, "That resource no longer exists", 404)


def _done(notice: str) -> Redirect:
    return Redirect(f"{PATH}?notice={notice}", status_code=303)


def _text(form, name: str) -> str:
    value = form.get(name, "")
    return value if isinstance(value, str) else ""


class ResourceController(Controller):
    path = PATH
    guards = [require(Permission.USE_ACADEMY, "academy")]

    @get()
    async def index(self, request: Request, notice: str = "") -> Template:
        return await self._index(request, notice=present.NOTICES.get(notice, ""))

    async def _index(self, request: Request, error: str = "", notice: str = "", file_values: dict | None = None,
                     link_values: dict | None = None) -> Template:
        found, me = services(request).resources, await _me(request)
        owned = await found.mine(me) if me else []
        others = await found.shared_by_others(me) if me else []
        names = dict(await services(request).exams.staff_members())
        return app_page(request, "academy_resources.html", PATH, title="Resources", subtitle=SUBTITLE, empty=EMPTY,
                        notice=notice, error=error, mine=present.mine(owned), others=present.shared(others, names),
                        file_fields=present.file_fields(file_values or {}),
                        link_fields=present.link_fields(link_values or {}),
                        upload_hint=upload_hint(request.app.state.live.current().max_upload_mb))

    @post("/file", status_code=200)
    async def add_file(self, request: Request) -> Redirect | Template:
        form = await request.form()
        upload = form.get("file")
        values = {"title": _text(form, "title"), "description": _text(form, "description")}
        if not isinstance(upload, UploadFile) or not upload.filename:
            return await self._index(request, "Choose a PDF file.", file_values=values)
        me = await _me(request)
        if me is None:
            raise _not_found()
        try:
            await services(request).resources.add_file(
                me, await _who(request, me), values["title"], values["description"], upload.filename,
                await upload.read(), request.app.state.live.current().max_upload_mb)
        except Rejected as refusal:
            return await self._index(request, message(refusal.code), file_values=values)
        return _done("added")

    @post("/link", status_code=200)
    async def add_link(self, request: Request) -> Redirect | Template:
        form = await request.form()
        values = {"title": _text(form, "title"), "description": _text(form, "description"), "url": _text(form, "url")}
        me = await _me(request)
        if me is None:
            raise _not_found()
        try:
            await services(request).resources.add_link(me, await _who(request, me), **values)
        except Rejected as refusal:
            return await self._index(request, message(refusal.code), link_values=values)
        return _done("added")

    @get("/{resource_id:str}/edit")
    async def edit(self, request: Request, resource_id: str) -> Template:
        return await self._edit(request, resource_id)

    async def _edit(self, request: Request, resource_id: str, error: str = "", values: dict | None = None) -> Template:
        me = await _me(request)
        resource = await services(request).resources.visible(me, resource_id) if me else None
        if resource is None or resource.owner_id != me:
            raise _not_found()
        values = values or {"title": resource.title, "description": resource.description, "url": resource.url,
                            "shared": resource.shared}
        fields = present.link_fields(values) if resource.kind == "link" else present.file_fields(values)
        return app_page(request, "academy_resource_edit.html", PATH, title="Edit resource", subtitle=SUBTITLE,
                        error=error, fields=fields, resource_id=resource_id, shared=bool(values.get("shared")),
                        back=PATH)

    @post("/{resource_id:str}", status_code=200)
    async def update(self, request: Request, resource_id: str) -> Redirect | Template:
        form = await request.form()
        values = {"title": _text(form, "title"), "description": _text(form, "description"),
                  "url": _text(form, "url"), "shared": "shared" in form}
        me = await _me(request)
        if me is None:
            raise _not_found()
        try:
            changed = await services(request).resources.update(me, await _who(request, me), resource_id, **values)
        except Rejected as refusal:
            return await self._edit(request, resource_id, message(refusal.code), values)
        if changed is None:
            raise _not_found()
        return _done("updated")

    @post("/{resource_id:str}/delete", status_code=200)
    async def delete(self, request: Request, resource_id: str) -> Redirect:
        me = await _me(request)
        if me is None or not await services(request).resources.delete(me, await _who(request, me), resource_id):
            raise _not_found()
        return _done("deleted")

    @get("/{resource_id:str}/download")
    async def download(self, request: Request, resource_id: str) -> Response:
        me = await _me(request)
        found = await services(request).resources.download(me, resource_id) if me else None
        if found is None:
            raise _not_found()
        return pdf_response(*found)


PAGES = [ResourceController]
