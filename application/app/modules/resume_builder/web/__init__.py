"""What the module's web handlers share."""

from litestar import Request

from app.modules.resume_builder.container import Services

NOTICES = {"updated": "Changes saved.", "created": "Requirement saved.", "deleted": "Requirement deleted.",
           "person_deleted": "Person deleted.", "iems_fetched": "Profile fetched from IEMS.",
           "iems_fetched_no_photo": "Profile fetched from IEMS, but the photo could not be downloaded.", "reading": "The CV is being analyzed.",
           "file_deleted": "CV deleted.", "rating": "Rating started. Scores fill in below.",
           "compare_count": "Tick from 2 to 5 candidates that are rated for this requirement to compare them."}


def services(request: Request) -> Services:
    return request.app.state.resume_builder
