"""The Academy's own wording, beside the shared messages."""

from ai_kit.errors import message as shared_message

MESSAGES = {
    "bad_title": "Give the resource a title.",
    "bad_link": "Enter a link starting with http:// or https://.",
    "bad_course_title": "Give the course a title.",
    "bad_lesson": "Give the lesson a title and a note or a resource.",
    "bad_resource": "Choose one of your own resources.",
    "no_lessons": "Add at least one lesson before submitting for review.",
    "last_lesson": "An approved course needs at least one lesson.",
    "in_use": "This resource is used in a lesson. Remove it from the lesson first.",
    "own_course": "You cannot enrol in your own course.",
    "not_published": "This course is not open for enrolment.",
    "bad_state": "That is not possible in the course's current state.",
    "paused": "Resume the course before marking lessons done.",
    "bad_stars": "Choose 1 to 5 stars.",
    "bad_category": "Choose an active category for the course.",
    "bad_action": "That is not possible for this course now.",
    "needs_feedback": "Write feedback for the author first.",
    "bad_reviewer": "Choose another staff member as reviewer.",
    "bad_dates": "The end date cannot be before the start date.",
    "bad_date": "Enter dates as year-month-day.",
    "not_editable": "This course cannot be edited in its current status.",
    "has_learners": "Learners are enrolled in this course, so it cannot be deleted.",
}


def message(code: str) -> str:
    return shared_message(code, MESSAGES)
