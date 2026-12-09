"""The Academy's own wording, beside the shared messages."""

from ai_kit.errors import message as shared_message

MESSAGES = {
    "bad_title": "Give the resource a title.",
    "bad_link": "Enter a link starting with http:// or https://.",
    "bad_course_title": "Give the course a title.",
    "bad_topic_title": "Give the topic a title.",
    "bad_topic": "That topic is not part of this course.",
    "topic_not_empty": "Move or delete the topic's lessons first.",
    "bad_lesson": "Give the lesson a title.",
    "bad_content": "The page could not be saved: something in it is not allowed.",
    "content_too_long": "This page is too long. Split it into more lessons.",
    "not_image": "Upload a PNG, JPEG, GIF or WebP picture.",
    "image_too_large": "The picture is larger than 5 MB.",
    "not_video": "Upload an MP4 or WebM video.",
    "video_too_large": "The video is larger than 500 MB.",
    "bad_video": "Use a YouTube or Vimeo link, or upload the video.",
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
    "bad_name": "Enter a category name.",
    "duplicate_name": "A category with this name already exists here.",
    "bad_parent": "Choose a top-level category as the parent.",
    "parent_has_courses": "This category already has courses, so it cannot be split into sub-categories.",
    "has_learners": "Learners are enrolled in this course, so it cannot be deleted.",
    "import_busy": "An import is already running for this course.",
    "import_too_big": "This PDF has more topics or lessons than one import allows.",
}

# What the Admin is told where it differs from what the author is told.
ADMIN_MESSAGES = {
    "no_lessons": "Add at least one lesson before publishing.",
    "has_learners": "Learners are enrolled in this course, so it cannot be deleted. Unpublish it instead.",
}


def message(code: str) -> str:
    return shared_message(code, MESSAGES)


def admin_message(code: str) -> str:
    return message(code) if code not in ADMIN_MESSAGES else ADMIN_MESSAGES[code]
