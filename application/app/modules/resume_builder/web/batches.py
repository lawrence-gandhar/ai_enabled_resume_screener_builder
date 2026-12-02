"""Pause, resume and retry on a batch, from whichever screen shows it."""

from litestar import Controller, Request, Response, post
from service_kit.auth.guards import ensure
from service_kit.errors import AppError, ErrorCode
from service_kit.web import actor, redirect

from app.modules.resume_builder.permissions import Permission
from app.modules.resume_builder.web import services

# A batch is controlled with the permission that starts it.
PERMISSION = {"analyze": (Permission.MANAGE_PEOPLE, "people"), "rate": (Permission.RUN_MATCHES, "matches")}
DEFAULT_BACK = "/people"


def safe_back(address: str) -> str:
    """Only a page of this site: starts with one slash, and is not a link to another host.

    Browsers read a backslash as a slash and drop tabs and line breaks, so those are refused too."""
    plain = all(32 <= ord(char) < 127 for char in address) and "\\" not in address
    return address if plain and address.startswith("/") and not address.startswith("//") else DEFAULT_BACK


async def _batch(request: Request, batch_id: str):
    batch = await services(request).batches.get(batch_id)
    if batch is None:
        raise AppError(ErrorCode.NOT_FOUND, "That batch no longer exists", 404)
    await ensure(request, *PERMISSION[batch.kind])
    return batch


class BatchController(Controller):
    path = "/batches/{batch_id:str}"

    @post("/pause", status_code=200)
    async def pause(self, request: Request, batch_id: str) -> Response:
        await _batch(request, batch_id)
        await services(request).batches.pause(actor(request), batch_id)
        return redirect(safe_back((await request.form()).get("back", "")))

    @post("/resume", status_code=200)
    async def resume(self, request: Request, batch_id: str) -> Response:
        await _batch(request, batch_id)
        await services(request).batches.resume(actor(request), batch_id)
        return redirect(safe_back((await request.form()).get("back", "")))

    @post("/retry", status_code=200)
    async def retry(self, request: Request, batch_id: str) -> Response:
        await _batch(request, batch_id)
        await services(request).batches.retry_failed(actor(request), batch_id)
        return redirect(safe_back((await request.form()).get("back", "")))
