"""The staff's Resources pages: add, link, edit, share, delete and download."""

from ai_kit.errors import Rejected
from ai_kit.files import upload_hint
from litestar import Controller, Request, get, post
from litestar.datastructures import UploadFile
from litestar.response import Redirect, Response, Template
from service_kit.auth.guards import require
from service_kit.web import app_page, pdf_response, redirect, refused

from app.modules.academy import authors
from app.modules.academy.errors import message
from app.modules.academy.permissions import Permission
from app.modules.academy.presenters import ratings as ratings_present, resources as present
from app.modules.academy.web.common import author as _me, not_found, go, panel, services, text as _text, who as _who
from app.modules.academy.web.staff import RESOURCES

PATH = present.PATH
SUBTITLE, EMPTY = RESOURCES.subtitle, RESOURCES.empty


def _done(notice: str) -> Redirect:
    return Redirect(f"{PATH}?notice={notice}", status_code=303)


class ResourceController(Controller):
    path = PATH
    guards = [require(Permission.USE_ACADEMY, "academy")]

    @get()
    async def index(self, request: Request, notice: str = "") -> Template:
        return await self._index(request, notice=present.NOTICES.get(notice, ""))

    async def _index(self, request: Request, notice: str = "") -> Template:
        found, me = services(request).resources, await _me(request)
        owned = await found.mine(me) if me else []
        others = await found.shared_by_others(me) if me else []
        names = await authors.names(services(request).exams)
        ratings = await services(request).ratings.summaries("resource", [r.id for r in owned])
        return app_page(request, "academy_resources.html", PATH, title="Resources", subtitle=SUBTITLE, notice=notice,
                        admin_user=me == authors.ADMIN,
                        mine_table=present.mine(owned, ratings, EMPTY), others_table=present.shared(others, names))

    def _file_panel(self, request: Request, values: dict, error: str = "") -> Template:
        hint = upload_hint(request.app.state.live.current().max_upload_mb)
        return panel(request, "Add file", f"{PATH}/file", present.add_file_fields(values, hint), "Add file",
                     "la-upload", multipart=True, error=error)

    def _link_panel(self, request: Request, values: dict, error: str = "") -> Template:
        return panel(request, "Add link", f"{PATH}/link", present.add_link_fields(values), "Add link", "la-link",
                     error=error)

    @get("/file/new")
    async def new_file(self, request: Request) -> Template:
        return self._file_panel(request, {})

    @get("/link/new")
    async def new_link(self, request: Request) -> Template:
        return self._link_panel(request, {})

    @post("/file", status_code=200)
    async def add_file(self, request: Request) -> Response | Template:
        form = await request.form()
        upload = form.get("file")
        values = {"title": _text(form, "title"), "description": _text(form, "description")}
        if not isinstance(upload, UploadFile) or not upload.filename:
            return self._file_panel(request, values, "Choose a PDF file.")
        me = await _me(request)
        if me is None:
            raise not_found("resource")
        try:
            await services(request).resources.add_file(
                me, await _who(request, me), values["title"], values["description"], upload.filename,
                await upload.read(), request.app.state.live.current().max_upload_mb)
        except Rejected as refusal:
            return self._file_panel(request, values, message(refusal.code))
        return go(request, f"{PATH}?notice=added")

    @post("/link", status_code=200)
    async def add_link(self, request: Request) -> Response | Template:
        form = await request.form()
        values = {"title": _text(form, "title"), "description": _text(form, "description"), "url": _text(form, "url")}
        me = await _me(request)
        if me is None:
            raise not_found("resource")
        try:
            await services(request).resources.add_link(me, await _who(request, me), **values)
        except Rejected as refusal:
            return self._link_panel(request, values, message(refusal.code))
        return go(request, f"{PATH}?notice=added")

    @get("/{resource_id:str}/edit")
    async def edit(self, request: Request, resource_id: str) -> Template:
        return await self._edit(request, resource_id)

    async def _edit(self, request: Request, resource_id: str, error: str = "", values: dict | None = None) -> Template:
        me = await _me(request)
        resource = await services(request).resources.visible(me, resource_id) if me else None
        if resource is None or resource.owner_id != me:
            raise not_found("resource")
        values = values or {"title": resource.title, "description": resource.description, "url": resource.url,
                            "shared": resource.shared}
        fields = present.link_fields(values) if resource.kind == "link" else present.file_fields(values)
        names = await authors.names(services(request).exams)
        heard = await services(request).ratings.comments(me, "resource", resource_id) or []
        table = ratings_present.comments_table("resource-ratings", ratings_present.lines(heard, names))
        return app_page(request, "academy_resource_edit.html", PATH, title="Edit resource", subtitle=SUBTITLE,
                        error=error, fields=fields, resource_id=resource_id, comments=table, back=PATH)

    @post("/{resource_id:str}", status_code=200)
    async def update(self, request: Request, resource_id: str) -> Redirect | Template:
        form = await request.form()
        values = {"title": _text(form, "title"), "description": _text(form, "description"),
                  "url": _text(form, "url"), "shared": "shared" in form}
        me = await _me(request)
        if me is None:
            raise not_found("resource")
        try:
            changed = await services(request).resources.update(me, await _who(request, me), resource_id, **values)
        except Rejected as refusal:
            return await self._edit(request, resource_id, message(refusal.code), values)
        if changed is None:
            raise not_found("resource")
        return _done("updated")

    @post("/{resource_id:str}/delete", status_code=200)
    async def delete(self, request: Request, resource_id: str) -> Response | Template:
        me = await _me(request)
        if me is None:
            raise not_found("resource")
        try:
            deleted = await services(request).resources.delete(me, await _who(request, me), resource_id)
        except Rejected as refusal:
            return refused(request, message(refusal.code))
        if not deleted:
            raise not_found("resource")
        return redirect(f"{PATH}?notice=deleted")

    @get("/{resource_id:str}/download")
    async def download(self, request: Request, resource_id: str) -> Response:
        me = await _me(request)
        found = await services(request).resources.download(me, resource_id) if me else None
        if found is None:
            raise not_found("resource")
        return pdf_response(*found)


PAGES = [ResourceController]
