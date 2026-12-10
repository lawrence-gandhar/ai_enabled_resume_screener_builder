"""Resume Builder's own messages, beside the shared ones."""

from ai_kit.errors import message as shared_message

MESSAGES = {
    "iems_not_configured": "IEMS is not set up: add IEMS_BASE_URL and IEMS_API_KEY to .env, then run docker compose up -d.",
    "iems_no_email": "This person has no email, so IEMS cannot be asked. Add one by uploading a CV that has it.",
    "iems_unauthorized": "IEMS refused the access key. Check IEMS_API_KEY in .env.",
    "iems_not_found": "IEMS has no active employee with this email.",
    "iems_invalid": "IEMS did not accept this email address.",
    "iems_rate_limited": "IEMS says too many requests were sent. Wait a minute and try again.",
    "iems_disabled": "The IEMS profile service is switched off. Ask the IEMS administrator.",
    "iems_photo": "The profile was fetched, but the photo could not be downloaded.",
    "iems_unavailable": "IEMS could not be reached or sent something unexpected. Try again in a moment.",
    "nothing_read": "No details could be read from this CV. Check the file or the model, then analyze it again.",
}


def message(code: str) -> str:
    return shared_message(code, MESSAGES)
