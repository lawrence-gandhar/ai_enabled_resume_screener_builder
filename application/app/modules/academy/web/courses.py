"""The staff's course pages: Create Course, the Course Catalog, reading a course and editing it."""

from ai_kit.errors import Rejected
from litestar import Controller, Request, get, post
from litestar.response import Redirect, Template
from service_kit.auth.guards import require
from service_kit.web import app_page

from app.modules.academy.categories.service import CategoryChoice
from app.modules.academy.errors import message
from app.modules.academy.permissions import Permission
from app.modules.academy.presenters import courses as present, learning as learn, ratings as rate, reviews as review
from app.modules.academy.web.common import me as _me, not_found, services, text as _text, who as _who
from app.modules.academy.web.rating_view import course_ratings
from app.modules.academy.web.staff import CATALOG, CREATED

PATH = present.PATH


def _missing():
    return not_found("course")


def _edit_address(course_id: str, notice: str = "saved") -> Redirect:
    return Redirect(f"{PATH}/{course_id}/edit?notice={notice}", status_code=303)


def _course_values(form) -> dict:
    return {"title": _text(form, "title"), "description": _text(form, "description"),
            "category_id": _text(form, "category_id")}


def _lesson_values(form) -> dict:
    return {"title": _text(form, "title"), "note": _text(form, "note"), "resource_id": _text(form, "resource_id")}


async def course_page(request: Request, course_id: str, error: str = "", notice: str = "") -> Template:
    """A course for reading, with the learner's controls; the learning routes re-render it with a refusal."""
    me = await _me(request)
    found = await services(request).courses.view(me, course_id) if me else None
    if found is None:
        raise _missing()
    names = dict(await services(request).exams.staff_members())
    author = names.get(found.course.owner_id, present.FORMER)
    own = found.course.owner_id == me
    base = f"{PATH}/{course_id}"
    reviews = services(request).reviews
    actions = [] if own else await reviews.actions(found.course, me, False)
    involved = own or bool(await reviews.roles(found.course, me, False))  # the author and the assigned reviewers
    history = await reviews.timeline(course_id) if involved else []
    progress = None if own else await services(request).learning.progress(me, course_id)
    standing = learn.learner(progress, base) if progress else None
    return app_page(request, "academy_course.html", CATALOG.address, title=found.course.title,
                    subtitle=CATALOG.subtitle, course=present.page(found, author),
                    lessons=present.lessons(found), own=own, error=error, notice=notice, base=base,
                    learner=standing, actions=review.buttons(actions),
                    history=review.timeline(history),
                    show_history=involved, **await course_ratings(request, me, found, names),
                    can_enrol=not own and standing is None and found.available,
                    edit=f"{base}/edit", back=CREATED.address if own else CATALOG.address)


class CourseController(Controller):
    path = "/academy"
    guards = [require(Permission.USE_ACADEMY, "academy")]

    @get("/created")
    async def created(self, request: Request, notice: str = "") -> Template:
        return await self._created(request, notice=present.CREATED_NOTICES.get(notice, ""))

    async def _created(self, request: Request, error: str = "", notice: str = "", values: dict | None = None) -> Template:
        me = await _me(request)
        owned = await services(request).courses.mine(me) if me else []
        categories = services(request).categories
        return app_page(request, "academy_courses.html", CREATED.address, title=CREATED.title,
                        subtitle=CREATED.subtitle, empty=CREATED.empty, notice=notice, error=error,
                        courses=present.mine(owned, await services(request).statuses.map(), await categories.labels(),
                                             await services(request).reviews.latest_feedback([c.id for c, _ in owned])),
                        fields=present.course_fields(values or {}, await categories.choices()))

    @get("/catalog")
    async def catalog(self, request: Request) -> Template:
        me = await _me(request)
        found = await services(request).courses.catalog(me) if me else []
        names = dict(await services(request).exams.staff_members())
        learning = services(request).learning
        counts = await learning.learner_counts([course.id for course, _ in found])
        mine = await learning.enrolled_course_ids(me) if me else set()
        ratings = await services(request).ratings.summaries("course", [course.id for course, _ in found])
        return app_page(request, "academy_catalog.html", CATALOG.address, title=CATALOG.title,
                        subtitle=CATALOG.subtitle, empty=CATALOG.empty,
                        courses=present.catalog(found, await services(request).statuses.map(), names, counts, mine, ratings))

    @post("/courses", status_code=200)
    async def create(self, request: Request) -> Redirect | Template:
        form = await request.form()
        values = _course_values(form)
        me = await _me(request)
        if me is None:
            raise _missing()
        try:
            course = await services(request).courses.create(me, await _who(request, me), **values)
        except Rejected as refusal:
            return await self._created(request, message(refusal.code), values=values)
        return Redirect(f"{PATH}/{course.id}/edit", status_code=303)

    @get("/courses/{course_id:str}")
    async def view(self, request: Request, course_id: str, notice: str = "") -> Template:
        return await course_page(request, course_id, notice={**learn.NOTICES, **rate.NOTICES, **review.NOTICES}.get(notice, ""))

    @get("/courses/{course_id:str}/edit")
    async def edit(self, request: Request, course_id: str, notice: str = "") -> Template:
        return await self._edit(request, course_id, notice={**present.EDIT_NOTICES, **review.NOTICES}.get(notice, ""))

    async def _edit(self, request: Request, course_id: str, error: str = "", notice: str = "",
                    values: dict | None = None, lesson_values: dict | None = None,
                    failed_lesson: str = "") -> Template:
        me = await _me(request)
        found = await services(request).courses.view(me, course_id) if me else None
        if found is None or found.course.owner_id != me:
            raise _missing()
        mine = await services(request).resources.mine(me)
        values = values or {"title": found.course.title, "description": found.course.description,
                            "category_id": found.course.category_id}
        categories = services(request).categories
        choices = await categories.choices()
        current = values["category_id"]
        if current and current not in {choice.id for choice in choices}:
            label = (await categories.labels()).get(current)
            if label:
                choices.append(CategoryChoice(current, label))  # kept in the list although deactivated
        rows = present.lessons(found)
        reviews = services(request).reviews
        return app_page(request, "academy_course_edit.html", CREATED.address, title="Edit course",
                        subtitle=CREATED.subtitle, error=error, notice=notice, course=present.page(found, ""),
                        fields=present.course_fields(values, choices), lessons=rows, resources=present.choices(mine),
                        new=lesson_values or {}, failed=failed_lesson, base=f"{PATH}/{course_id}",
                        back=CREATED.address, actions=review.buttons(await reviews.actions(found.course, me, False)),
                        history=review.timeline(await reviews.timeline(course_id)))

    @post("/courses/{course_id:str}/move", status_code=200)
    async def move(self, request: Request, course_id: str) -> Redirect | Template:
        """One move for the author and the reviewers alike; who the person is comes from the course."""
        form = await request.form()
        action, feedback = _text(form, "action"), _text(form, "feedback")
        me = await _me(request)
        found = await services(request).courses.view(me, course_id) if me else None
        if found is None:
            raise _missing()
        own = found.course.owner_id == me
        try:
            moved = await services(request).reviews.move(course_id, viewer=me, admin=False,
                                                         who=await _who(request, me), action=action, feedback=feedback)
        except Rejected as refusal:
            if own:
                return await self._edit(request, course_id, message(refusal.code))
            return await course_page(request, course_id, error=message(refusal.code))
        if moved is None:
            raise _missing()
        notice = action if action in review.NOTICES else "saved"
        if own:
            return _edit_address(course_id, notice)
        return Redirect(f"{PATH}/{course_id}?notice={notice}", status_code=303)

    @post("/courses/{course_id:str}", status_code=200)
    async def update(self, request: Request, course_id: str) -> Redirect | Template:
        form = await request.form()
        values = _course_values(form)
        me = await _me(request)
        if me is None:
            raise _missing()
        try:
            changed = await services(request).courses.update(me, await _who(request, me), course_id, **values)
        except Rejected as refusal:
            return await self._edit(request, course_id, message(refusal.code), values=values)
        if changed is None:
            raise _missing()
        return _edit_address(course_id)

    @post("/courses/{course_id:str}/delete", status_code=200)
    async def delete(self, request: Request, course_id: str) -> Redirect | Template:
        me = await _me(request)
        if me is None:
            raise _missing()
        try:
            deleted = await services(request).courses.delete(me, await _who(request, me), course_id)
        except Rejected as refusal:
            return await self._edit(request, course_id, message(refusal.code))
        if not deleted:
            raise _missing()
        return Redirect(f"{present.CREATED}?notice=deleted", status_code=303)

    @post("/courses/{course_id:str}/lessons", status_code=200)
    async def add_lesson(self, request: Request, course_id: str) -> Redirect | Template:
        values = _lesson_values(await request.form())
        me = await _me(request)
        if me is None:
            raise _missing()
        try:
            added = await services(request).courses.add_lesson(me, await _who(request, me), course_id, **values)
        except Rejected as refusal:
            return await self._edit(request, course_id, message(refusal.code), lesson_values=values)
        if added is None:
            raise _missing()
        return _edit_address(course_id)

    @post("/courses/{course_id:str}/lessons/{lesson_id:str}", status_code=200)
    async def update_lesson(self, request: Request, course_id: str, lesson_id: str) -> Redirect | Template:
        values = _lesson_values(await request.form())
        me = await _me(request)
        if me is None:
            raise _missing()
        try:
            changed = await services(request).courses.update_lesson(me, await _who(request, me), course_id,
                                                                    lesson_id, **values)
        except Rejected as refusal:
            return await self._edit(request, course_id, message(refusal.code), lesson_values=values,
                                    failed_lesson=lesson_id)
        if changed is None:
            raise _missing()
        return _edit_address(course_id)

    @post("/courses/{course_id:str}/lessons/{lesson_id:str}/delete", status_code=200)
    async def delete_lesson(self, request: Request, course_id: str, lesson_id: str) -> Redirect | Template:
        me = await _me(request)
        if me is None:
            raise _missing()
        try:
            deleted = await services(request).courses.delete_lesson(me, await _who(request, me), course_id, lesson_id)
        except Rejected as refusal:
            return await self._edit(request, course_id, message(refusal.code))
        if not deleted:
            raise _missing()
        return _edit_address(course_id)

    @post("/courses/{course_id:str}/lessons/{lesson_id:str}/move", status_code=200)
    async def move_lesson(self, request: Request, course_id: str, lesson_id: str) -> Redirect | Template:
        direction = _text(await request.form(), "direction")
        me = await _me(request)
        if me is None:
            raise _missing()
        try:
            moved = await services(request).courses.move_lesson(
                me, await _who(request, me), course_id, lesson_id, "up" if direction == "up" else "down")
        except Rejected as refusal:
            return await self._edit(request, course_id, message(refusal.code))
        if not moved:
            raise _missing()
        return _edit_address(course_id)


PAGES = [CourseController]
