"""The Academy's own wording, beside the shared messages."""

from ai_kit.errors import message as shared_message

MESSAGES = {
    "bad_title": "Give the resource a title.",
    "bad_link": "Enter a link starting with http:// or https://.",
    "bad_course_title": "Give the course a title.",
    "bad_lesson": "Give the lesson a title and a note or a resource.",
    "bad_resource": "Choose one of your own resources.",
    "no_lessons": "Add at least one lesson before publishing.",
    "last_lesson": "A published course needs at least one lesson. Unpublish it first.",
    "in_use": "This resource is used in a lesson. Remove it from the lesson first.",
}


def message(code: str) -> str:
    return shared_message(code, MESSAGES)
