"""What the module's web handlers share."""

from litestar import Request

from app.modules.interview_management.container import Services

NOTICES = {
    "linked": "Links saved.", "saved": "Changes saved.", "enabled": "Participant enabled.",
    "disabled": "Participant disabled.", "deleted": "Participant deleted.", "assigned": "Participants saved.",
    "opened": "Test opened.", "closed": "Test closed.", "retake": "Another attempt allowed.",
}


def services(request: Request) -> Services:
    return request.app.state.interviews
