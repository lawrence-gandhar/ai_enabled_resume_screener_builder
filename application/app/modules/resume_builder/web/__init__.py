"""What the module's web handlers share."""

from typing import Annotated

from litestar import Request, Response
from litestar.enums import RequestEncodingType
from litestar.params import Body
from litestar.response import Template
from service_kit.web import page

from app.modules.resume_builder.container import Services

FormData = Annotated[dict[str, str], Body(media_type=RequestEncodingType.URL_ENCODED)]
NOTICES = {"updated": "Changes saved.", "created": "Requirement saved.", "deleted": "Requirement deleted.",
           "person_deleted": "Person deleted.", "reading": "The CV is being analyzed.",
           "file_deleted": "CV deleted.", "rating": "Rating started. Scores fill in below."}


def services(request: Request) -> Services:
    return request.app.state.resume_builder


def actor(request: Request) -> str:
    return request.session["user"]


def redirect(url: str) -> Response:
    return Response(None, status_code=204, headers={"HX-Redirect": url})


def refused(request: Request, text: str) -> Template:
    """A message only; the page stays as it is."""
    response = page(request, "messages.html", messages=[(text, "danger")])
    response.headers["HX-Reswap"] = "none"
    return response
