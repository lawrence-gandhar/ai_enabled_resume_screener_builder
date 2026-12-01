"""What the module's web handlers share."""

from litestar import Request

from app.modules.resume_builder.container import Services

NOTICES = {"updated": "Changes saved.", "created": "Requirement saved.", "deleted": "Requirement deleted.",
           "person_deleted": "Person deleted.", "reading": "The CV is being analyzed.",
           "file_deleted": "CV deleted.", "rating": "Rating started. Scores fill in below."}


def services(request: Request) -> Services:
    return request.app.state.resume_builder
