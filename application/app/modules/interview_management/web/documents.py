"""Web handlers for documents."""

from ai_kit.errors import Rejected
from ai_kit.files import MAX_FILES, upload_hint
from ai_kit.jobs import is_busy
from litestar import Controller, Request, Response, get, post
from litestar.datastructures import UploadFile
from litestar.params import Parameter
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.paging import link, paged
from service_kit.web import actor, app_page, page, redirect

from app.modules.interview_management.errors import message
from app.modules.interview_management.permissions import Permission
from app.modules.interview_management.presenters import documents as presenter
from app.modules.interview_management.presenters import requirements as requirement_presenter
from app.modules.interview_management.web import NOTICES, services

PATH = "/interview/documents"


def _count(number: int) -> str:
    return f"{number} document{'s' if number > 1 else ''}"


async def _context(request: Request, query: str = "", number: int = 1) -> dict:
    found = services(request).documents
    documents = await found.list()
    wanted = query.strip().casefold()
    shown, pages = paged([d for d in documents if wanted in d.filename.casefold()], number,
                         link(PATH, q=query))
    pending = presenter.pending_list(documents, found.needs_vectors)
    back = {"q": query, "page": str(pages.current)}
    links = await services(request).links.by_document()
    return {
        "pending": pending if pending.rows else None,
        "table_data": presenter.documents_table(shown, found.needs_vectors, links, back),
        "pages": pages, "total": len(documents), "query": query,
        "refresh": link(f"{PATH}/table", q=query, page=pages.current),
        "polling": any(is_busy(d) for d in documents),
    }


async def _region(request: Request, messages: list[tuple[str, str]] = (), query: str = "",
                  number: int = 1) -> Template:
    return page(request, "interview_documents_region.html", messages=messages,
                **await _context(request, query, number))


class DocumentController(Controller):
    path = PATH
    guards = [require(Permission.MANAGE_DOCUMENTS, "documents")]

    @get()
    async def index(self, request: Request, q: str = "",
                    number: int = Parameter(query="page", default=1), notice: str = "") -> Template:
        return app_page(request, "interview_documents.html", PATH, title="Documents", messages=(),
                        notice=NOTICES.get(notice),
                        upload_hint=upload_hint(request.app.state.live.current().max_upload_mb), **await _context(request, q, number))

    @get("/table")
    async def table(self, request: Request, q: str = "",
                    number: int = Parameter(query="page", default=1)) -> Template:
        return await _region(request, query=q, number=number)

    @post(status_code=200)
    async def upload(self, request: Request) -> Template:
        form = await request.form()
        files = [f for f in form.getall("files", []) if isinstance(f, UploadFile) and f.filename]
        if not files:
            return await _region(request, [("Choose at least one PDF file.", "danger")])
        if len(files) > MAX_FILES:
            return await _region(request, [(message("too_many_files"), "danger")])
        messages, added = [], 0
        for file in files:
            try:
                await services(request).documents.upload(actor(request), file.filename, await file.read())
                added += 1
            except Rejected as refusal:
                messages.append((f"{file.filename}: {message(refusal.code)}", "danger"))
        if added:
            messages.append((f"{_count(added)} uploaded. Tick them and press Vectorize.", "success"))
        return await _region(request, messages)

    @post("/vectorize", status_code=200)
    async def vectorize(self, request: Request) -> Template:
        form = await request.form()
        documents = services(request).documents
        if form.get("all"):
            ids = [d.id for d in await documents.list() if documents.needs_vectors(d)]
        else:
            ids = form.getall("ids", [])
        if not ids:
            return await _region(request, [("Tick at least one document.", "danger")])
        queued = await documents.vectorize(actor(request), ids)
        if not queued:
            nothing = "Nothing to vectorize: those documents are ready, being vectorized or deleted."
            return await _region(request, [(nothing, "warning")])
        return await _region(request, [(f"Vectorizing {_count(queued)}.", "success")])

    @post("/{document_id:str}/delete", status_code=200)
    async def remove(self, request: Request, document_id: str) -> Template:
        form = await request.form()
        document = await services(request).documents.delete(actor(request), document_id)
        number = str(form.get("page", "1"))
        return await _region(request, [(f"{document.filename} deleted.", "success")], str(form.get("q", "")),
                             int(number) if number.isdigit() else 1)

    @get("/{document_id:str}/requirements")
    async def choose(self, request: Request, document_id: str, q: str = "",
                     number: int = Parameter(query="page", default=1)) -> Template:
        found = services(request)
        document = await found.documents.get(document_id)
        wanted = q.strip().casefold()
        everything = await found.links.requirements()
        base = f"{PATH}/{document_id}/requirements"
        shown, pages = paged([r for r in everything if wanted in r.title.casefold()], number, link(base, q=q))
        linked = {r.id for r in (await found.links.by_document()).get(document_id, [])}
        empty = "No requirements match your search." if everything else "No requirements yet. Add one on Requirements."
        return app_page(request, "interview_choose.html", PATH, title="Choose requirements",
                        summary=document.filename, back=PATH, back_label="All documents", search_action=base,
                        search_hint="Search by title", card_title="Requirements", query=q, pages=pages,
                        chooser=requirement_presenter.choose_requirements(document_id, shown, linked, empty))

    @post("/{document_id:str}/requirements", status_code=200)
    async def save_requirements(self, request: Request, document_id: str) -> Response:
        form = await request.form()
        await services(request).links.set_for_document(
            actor(request), document_id, form.getall("shown", []), form.getall("ids", []))
        return redirect(f"{PATH}?notice=linked")
