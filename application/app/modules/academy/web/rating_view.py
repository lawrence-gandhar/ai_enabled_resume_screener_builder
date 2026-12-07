"""What the course page needs to show ratings: averages, the reader's forms and the author's comments."""

from litestar import Request

from app.modules.academy.courses.service import CourseView
from app.modules.academy.presenters import ratings as present
from app.modules.academy.web.common import services


async def course_ratings(request: Request, me: str, found: CourseView, names: dict[str, str]) -> dict:
    """Template values: `rating` for the course and `resource_ratings` by resource id."""
    ratings, course = services(request).ratings, found.course
    resources = {rid: resource for item in found.lessons for rid, resource in item.resources.items()}
    summaries = await ratings.summaries("resource", list(resources))
    shown = {}
    for resource in resources.values():
        form = None
        if await ratings.can_rate_resource(me, course.id, resource.id):
            earlier = await ratings.mine(me, "resource", resource.id)
            form = present.form(present.resource_action(course.id, resource.id), earlier, f"resource-{resource.id}")
        shown[resource.id] = present.rated(resource.title, summaries[resource.id], form)
    own = course.owner_id == me
    course_form = None
    if await ratings.can_rate_course(me, course.id):
        course_form = present.form(present.course_action(course.id), await ratings.mine(me, "course", course.id), "course")
    summary = (await ratings.summaries("course", [course.id]))[course.id]
    comments, owned = None, []
    if own:
        comments = present.comments_table(
            "course-ratings-table", present.lines(await ratings.comments(me, "course", course.id) or [], names))
        for resource in resources.values():
            heard = await ratings.comments(me, "resource", resource.id)  # None unless the author owns it
            if heard is not None:
                owned.append(present.rated(resource.title, summaries[resource.id], None,
                                           present.comments_table(f"resource-ratings-{resource.id}",
                                                                      present.lines(heard, names))))
    return {"rating": present.rated(course.title, summary, course_form, comments), "resource_ratings": shown,
            "owned_ratings": owned}
