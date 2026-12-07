"""The Admin's Academy pages: every course, its learners, comments, review, reviewers and dates."""

from ai_kit.errors import Rejected
from litestar import Controller, Request, Response, get, post
from litestar.response import Template
from service_kit.auth.guards import require
from service_kit.web import actor, app_page, redirect, refused

from app.modules.academy import authors
from app.modules.academy.errors import admin_message as message
from app.modules.academy.permissions import Permission
from app.modules.academy.presenters import admin as present, courses, reviews as review
from app.modules.academy.web.common import not_found, services, text

PATH = present.PATH


def _missing():
    return not_found("course")


def _done(course_id: str, notice: str) -> Response:
    return redirect(f"{PATH}/{course_id}?notice={notice}")


async def course_page(request: Request, course_id: str, notice: str = "") -> Template:
    """The course for the Admin, with the review controls."""
    found = await services(request).admin.detail(course_id)
    if found is None:
        raise _missing()
    draft = await services(request).versions.draft(course_id)
    reviews = services(request).reviews
    reviewers = await reviews.reviewers(course_id)
    staff = await services(request).exams.staff_members()
    course = found.course
    return app_page(request, "academy_admin_course.html", PATH, title=course.title,
                    subtitle="Review, reviewers, availability, learners and lessons.", course=present.detail(found),
                    back=PATH, base=f"{PATH}/{course_id}", notice=notice,
                    own_actions=present.own_actions(course, found.status, draft),
                    version=present.version_line(course, draft),
                    actions=review.buttons(await reviews.actions(course, None, True)), feedback=review.feedback_field(),
                    reviewers=present.reviewers_table(reviewers, course_id),
                    reviewer_field=present.reviewer_field(staff, course.owner_id, reviewers),
                    date_fields=present.date_fields(course.starts_on, course.ends_on),
                    history=review.timeline(await reviews.timeline(course_id)))


class AdminController(Controller):
    path = PATH
    guards = [require(Permission.MANAGE_ACADEMY, "academy")]

    @get()
    async def index(self, request: Request) -> Template:
        shown = present.filters(request.query_params)
        found = services(request)
        return app_page(request, "academy_admin_courses.html", PATH, title="Courses",
                        subtitle="Every course, its author, availability and learners.",
                        fields=present.filter_fields(
                            shown, [(s.id, s.label) for s in await found.statuses.all()],
                            sorted((await found.categories.labels()).items(), key=lambda pair: pair[1]),
                            [(authors.ADMIN, "Admin"), *await found.exams.staff_members()]),
                        table_data=present.courses_table(await found.admin.courses(shown), shown != present.filters({})), clear=PATH,
                        notice=present.NOTICES.get(request.query_params.get("notice", ""), ""))

    @get("/{course_id:str}")
    async def show(self, request: Request, course_id: str, notice: str = "") -> Template:
        return await course_page(request, course_id, notice=present.NOTICES.get(notice, ""))

    @post("/{course_id:str}/delete", status_code=200)
    async def delete(self, request: Request, course_id: str) -> Response | Template:
        try:
            deleted = await services(request).admin.delete(actor(request), course_id)
        except Rejected as refusal:
            return refused(request, message(refusal.code))
        if not deleted:
            raise _missing()
        return redirect(f"{PATH}?notice=deleted")

    async def _version(self, request: Request, course_id: str, name: str) -> Response | Template:
        """Run one of the version actions on an Admin course."""
        try:
            found = await getattr(services(request).versions, name)(actor(request), course_id)
        except Rejected as refusal:
            return refused(request, message(refusal.code))
        if found is None:
            raise _missing()
        if name == "edit":
            return redirect(f"{courses.PATH}/{found.id}/edit")
        return _done(course_id, name)

    @post("/{course_id:str}/edit", status_code=200)
    async def edit(self, request: Request, course_id: str) -> Response | Template:
        return await self._version(request, course_id, "edit")

    @post("/{course_id:str}/publish", status_code=200)
    async def publish(self, request: Request, course_id: str) -> Response | Template:
        return await self._version(request, course_id, "publish")

    @post("/{course_id:str}/unpublish", status_code=200)
    async def unpublish(self, request: Request, course_id: str) -> Response | Template:
        return await self._version(request, course_id, "unpublish")

    @post("/{course_id:str}/discard", status_code=200)
    async def discard(self, request: Request, course_id: str) -> Response | Template:
        return await self._version(request, course_id, "discard")

    @post("/{course_id:str}/move", status_code=200)
    async def move(self, request: Request, course_id: str) -> Response | Template:
        form = await request.form()
        action = text(form, "action")
        try:
            moved = await services(request).reviews.move(course_id, viewer=None, admin=True, who=actor(request),
                                                         action=action, feedback=text(form, "feedback"))
        except Rejected as refusal:
            return refused(request, message(refusal.code))
        if moved is None:
            raise _missing()
        return _done(course_id, action if action in present.NOTICES else "saved")

    @post("/{course_id:str}/reviewers", status_code=200)
    async def assign(self, request: Request, course_id: str) -> Response | Template:
        try:
            done = await services(request).reviews.assign(actor(request), course_id,
                                                          text(await request.form(), "reviewer_id"))
        except Rejected as refusal:
            return refused(request, message(refusal.code))
        if not done:
            raise _missing()
        return _done(course_id, "assigned")

    @post("/{course_id:str}/reviewers/{reviewer_id:str}/remove", status_code=200)
    async def unassign(self, request: Request, course_id: str, reviewer_id: str) -> Response:
        if not await services(request).reviews.unassign(actor(request), course_id, reviewer_id):
            raise _missing()
        return _done(course_id, "removed")

    @post("/{course_id:str}/dates", status_code=200)
    async def dates(self, request: Request, course_id: str) -> Response | Template:
        form = await request.form()
        try:
            starts, ends = present.parse_day(text(form, "starts_on")), present.parse_day(text(form, "ends_on"))
            changed = await services(request).reviews.set_dates(actor(request), course_id, starts, ends)
        except ValueError:
            return refused(request, message("bad_date"))
        except Rejected as refusal:
            return refused(request, message(refusal.code))
        if changed is None:
            raise _missing()
        return _done(course_id, "dates")


PAGES = [AdminController]
