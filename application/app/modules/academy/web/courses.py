"""The staff's course pages: Create Course, the Course Catalog, reading a course and editing it."""

import secrets

from ai_kit.errors import Rejected
from litestar import Controller, Request, get, post
from litestar.response import Redirect, Response, Template
from service_kit.app import SECURITY_HEADERS
from service_kit.auth.guards import require
from service_kit.web import app_page, page, redirect, refused

from app.modules.academy import authors
from app.modules.academy.courses.content import FRAMES
from app.modules.academy.courses.service import MAX_VIDEO_MB
from app.modules.academy.categories.service import CategoryChoice
from app.modules.academy.presenters.admin import PATH as ADMIN_COURSES
from app.modules.academy.errors import message
from app.modules.academy.permissions import Permission
from app.modules.academy.presenters import courses as present, learning as learn, ratings as rate, reviews as review
from app.modules.academy.web.common import author as _author, htmx, me as _me, not_found, go, panel, services, text as _text, who as _who
from app.modules.academy.web.media import ranged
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
    values = {"title": _text(form, "title")}
    if "topic_id" in form:
        values["topic_id"] = _text(form, "topic_id")
    return values


def _page_policy(response: Template, nonce: str = "") -> Template:
    """A lesson page may embed the video players; the editor's styles are allowed by a token made for this response."""
    policy = f"{SECURITY_HEADERS['content-security-policy']}; frame-src {' '.join(FRAMES)}"
    if nonce:
        policy += f"; style-src 'self' 'nonce-{nonce}'"
    response.headers["content-security-policy"] = policy
    return response


async def course_page(request: Request, course_id: str, error: str = "", notice: str = "",
                      lesson_id: str = "") -> Template:
    """A course for reading, with the learner's controls; the learning routes re-render it with a refusal."""
    me = await _me(request)
    found = await services(request).courses.view(me, course_id) if me else None
    if found is None:
        raise _missing()
    names = await authors.names(services(request).exams)
    author = names.get(found.course.owner_id, present.FORMER)
    own = found.course.owner_id == me
    base = f"{PATH}/{course_id}"
    reviews = services(request).reviews
    actions = [] if own else await reviews.actions(found.course, me, False)
    involved = own or bool(await reviews.roles(found.course, me, False))  # the author and the assigned reviewers
    history = await reviews.timeline(course_id) if involved else []
    progress = None if own else await services(request).learning.progress(me, course_id)
    standing = learn.learner(progress, base) if progress else None
    shown = await course_ratings(request, me, found, names)
    chosen = present.selected(found, base, lesson_id) if lesson_id else None
    if lesson_id and chosen is None:
        raise not_found("lesson")
    done_ids = standing.done_ids if standing else frozenset()
    response = app_page(request, "academy_course.html", CATALOG.address, title=found.course.title,
                    subtitle=CATALOG.subtitle, course=present.page(found, author),
                    outline=present.outline(found, base, lesson_id, done_ids), selected=chosen,
                    done=lesson_id in done_ids, own=own, error=error, notice=notice, base=base,
                    learner=standing, actions=review.buttons(actions), feedback=review.feedback_field(),
                    history=review.timeline(history),
                    show_history=involved, **shown,
                    can_enrol=not own and standing is None and found.available,
                    edit=f"{base}/edit", back=CREATED.address if own else CATALOG.address)
    return _page_policy(response) if chosen else response


class CourseController(Controller):
    path = "/academy"
    guards = [require(Permission.USE_ACADEMY, "academy")]

    @get("/created")
    async def created(self, request: Request, notice: str = "") -> Template:
        return await self._created(request, notice=present.CREATED_NOTICES.get(notice, ""))

    async def _created(self, request: Request, notice: str = "") -> Template:
        me = await _me(request)
        owned = await services(request).courses.mine(me) if me else []
        categories = services(request).categories
        return app_page(request, "academy_courses.html", CREATED.address, title=CREATED.title,
                        subtitle=CREATED.subtitle, notice=notice,
                        courses=present.created_table(
                            present.mine(owned, await services(request).statuses.map(), await categories.labels(),
                                         await services(request).reviews.latest_feedback([c.id for c, _ in owned])),
                            CREATED.empty))

    @get("/catalog")
    async def catalog(self, request: Request) -> Template:
        me = await _me(request)
        found = await services(request).courses.catalog(me) if me else []
        names = await authors.names(services(request).exams)
        learning = services(request).learning
        counts = await learning.learner_counts([course.id for course, _ in found])
        mine = await learning.enrolled_course_ids(me) if me else set()
        ratings = await services(request).ratings.summaries("course", [course.id for course, _ in found])
        return app_page(request, "academy_catalog.html", CATALOG.address, title=CATALOG.title,
                        subtitle=CATALOG.subtitle,
                        courses=present.catalog_table(
                            present.catalog(found, await services(request).statuses.map(), names, counts, mine,
                                            ratings), CATALOG.empty))

    async def _course_panel(self, request: Request, values: dict, error: str = "") -> Template:
        choices = await services(request).categories.choices()
        return panel(request, "Add course", PATH, present.course_fields(values, choices), "Create course",
                     "la-plus", error=error)

    @get("/courses/new")
    async def new_course(self, request: Request) -> Template:
        return await self._course_panel(request, {})

    @post("/courses", status_code=200)
    async def create(self, request: Request) -> Response | Template:
        form = await request.form()
        values = _course_values(form)
        me = await _author(request)
        if me is None:
            raise _missing()
        try:
            course = await services(request).courses.create(me, await _who(request, me), **values)
        except Rejected as refusal:
            return await self._course_panel(request, values, message(refusal.code))
        return go(request, f"{PATH}/{course.id}/edit")

    @get("/courses/{course_id:str}")
    async def view(self, request: Request, course_id: str, notice: str = "", lesson: str = "") -> Template:
        return await course_page(request, course_id, notice={**learn.NOTICES, **rate.NOTICES, **review.NOTICES}.get(notice, ""),
                                 lesson_id=lesson)

    @get("/courses/{course_id:str}/edit")
    async def edit(self, request: Request, course_id: str, notice: str = "", lesson: str = "") -> Template:
        return await self._edit(request, course_id, notice={**present.EDIT_NOTICES, **review.NOTICES}.get(notice, ""),
                                lesson_id=lesson)

    async def _edit(self, request: Request, course_id: str, error: str = "", notice: str = "",
                    values: dict | None = None, lesson_id: str = "") -> Template:
        me = await _author(request)
        found = await services(request).courses.view(me, course_id) if me else None
        if found is None or found.course.owner_id != me:
            raise _missing()
        values = values or {"title": found.course.title, "description": found.course.description,
                            "category_id": found.course.category_id}
        categories = services(request).categories
        choices = await categories.choices()
        current = values["category_id"]
        if current and current not in {choice.id for choice in choices}:
            label = (await categories.labels()).get(current)
            if label:
                choices.append(CategoryChoice(current, label))  # kept in the list although deactivated
        shown = present.page(found, "")
        base = f"{PATH}/{course_id}"
        chosen = present.selected(found, f"{base}/edit", lesson_id) if lesson_id else None
        if lesson_id and chosen is None:
            raise not_found("lesson")
        own = me == authors.ADMIN
        live = found.course.draft_of or course_id
        back = f"{ADMIN_COURSES}/{live}" if own else CREATED.address
        reviews = services(request).reviews
        editor = None
        if chosen and shown.editable:
            editor = {"content": {"blocks": chosen.source},
                      "resources": [{"id": c.id, "title": c.title}
                                    for c in present.choices(await services(request).resources.mine(me))],
                      "save": f"{base}/lessons/{lesson_id}/content", "upload": f"{base}/images",
                      "video": f"{base}/videos", "video_mb": MAX_VIDEO_MB,
                      "nonce": secrets.token_urlsafe(16)}
        response = app_page(request, "academy_course_edit.html", ADMIN_COURSES if own else CREATED.address,
                        title="Edit course", subtitle="" if own else CREATED.subtitle, admin_course=own,
                        publish=f"{ADMIN_COURSES}/{live}/publish", draft=bool(found.course.draft_of), error=error, notice=notice, course=shown,
                        fields=present.course_fields(values, choices),
                        outline=present.outline(found, f"{base}/edit", lesson_id, editable=shown.editable),
                        selected=chosen, tools=present.lesson_tools(chosen.row) if chosen and shown.editable else None,
                        base=base, back=back,
                        buttons=present.header_buttons(await reviews.actions(found.course, me, False)),
                        history=review.timeline(await reviews.timeline(course_id)), editor=editor,
                        importing=present.import_view(await services(request).imports.latest(me, course_id), base))
        return _page_policy(response, editor["nonce"] if editor else "") if chosen else response

    @post("/courses/{course_id:str}/move", status_code=200)
    async def move(self, request: Request, course_id: str) -> Response | Template:
        """One move for the author and the reviewers alike; who the person is comes from the course."""
        form = await request.form()
        action, feedback = _text(form, "action"), _text(form, "feedback")
        me = await _me(request)
        found = await services(request).courses.view(me, course_id) if me else None
        if found is None:
            raise _missing()
        try:
            moved = await services(request).reviews.move(course_id, viewer=me, admin=False,
                                                         who=await _who(request, me), action=action, feedback=feedback)
        except Rejected as refusal:
            return refused(request, message(refusal.code))
        if moved is None:
            raise _missing()
        notice = action if action in review.NOTICES else "saved"
        edit = "/edit" if found.course.owner_id == me else ""  # the author returns to the editor, a reviewer to the course
        return redirect(f"{PATH}/{course_id}{edit}?notice={notice}")

    @post("/courses/{course_id:str}", status_code=200)
    async def update(self, request: Request, course_id: str) -> Redirect | Template:
        form = await request.form()
        values = _course_values(form)
        me = await _author(request)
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
    async def delete(self, request: Request, course_id: str) -> Response | Template:
        me = await _author(request)
        if me is None:
            raise _missing()
        try:
            deleted = await services(request).courses.delete(me, await _who(request, me), course_id)
        except Rejected as refusal:
            return refused(request, message(refusal.code))
        if not deleted:
            raise _missing()
        return redirect(f"{present.CREATED}?notice=deleted")

    async def _lesson_panel(self, request: Request, course_id: str, values: dict | None = None,
                            lesson_id: str = "", error: str = "", topic_id: str = "") -> Response | Template:
        """The add or edit lesson form for the side panel; only the author, and only while the course can be edited."""
        me = await _author(request)
        found = await services(request).courses.view(me, course_id) if me else None
        if found is None or found.course.owner_id != me:
            raise _missing()
        if not present.page(found, "").editable:
            return refused(request, message("not_editable"))
        shown = values
        if lesson_id:
            row = next((row for row in present.lessons(found) if row.id == lesson_id), None)
            if row is None:
                raise not_found("lesson")
            shown = values or {"title": row.title, "topic_id": row.topic_id}
        base = f"{PATH}/{course_id}/lessons"
        if lesson_id:
            return panel(request, "Edit lesson", f"{base}/{lesson_id}", present.lesson_fields(shown, "edit-lesson", found.topics),
                         "Save lesson", "la-save", error=error)
        return panel(request, "Add lesson", base, present.lesson_fields(shown or {"topic_id": topic_id}, topics=found.topics),
                     "Add lesson", "la-plus",
                     error=error)

    @get("/courses/{course_id:str}/lessons/new")
    async def new_lesson(self, request: Request, course_id: str, topic: str = "") -> Response | Template:
        return await self._lesson_panel(request, course_id, topic_id=topic)

    @get("/courses/{course_id:str}/lessons/{lesson_id:str}/edit")
    async def edit_lesson(self, request: Request, course_id: str, lesson_id: str) -> Response | Template:
        return await self._lesson_panel(request, course_id, lesson_id=lesson_id)

    @post("/courses/{course_id:str}/lessons", status_code=200)
    async def add_lesson(self, request: Request, course_id: str) -> Response | Template:
        form = await request.form()
        values = _lesson_values(form)
        me = await _author(request)
        if me is None:
            raise _missing()
        try:
            added = await services(request).courses.add_lesson(me, await _who(request, me), course_id,
                                                              content=_text(form, "content"), **values)
        except Rejected as refusal:
            return await self._lesson_panel(request, course_id, values, error=message(refusal.code))
        if added is None:
            raise _missing()
        return go(request, f"{PATH}/{course_id}/edit?lesson={added.id}&notice=saved")

    @post("/courses/{course_id:str}/lessons/{lesson_id:str}", status_code=200)
    async def update_lesson(self, request: Request, course_id: str, lesson_id: str) -> Response | Template:
        values = _lesson_values(await request.form())
        me = await _author(request)
        if me is None:
            raise _missing()
        try:
            changed = await services(request).courses.update_lesson(me, await _who(request, me), course_id,
                                                                    lesson_id, **values)
        except Rejected as refusal:
            return await self._lesson_panel(request, course_id, values, lesson_id, message(refusal.code))
        if changed is None:
            raise _missing()
        return go(request, f"{PATH}/{course_id}/edit?lesson={lesson_id}&notice=saved")

    @post("/courses/{course_id:str}/lessons/{lesson_id:str}/delete", status_code=200)
    async def delete_lesson(self, request: Request, course_id: str, lesson_id: str) -> Response | Template:
        me = await _author(request)
        if me is None:
            raise _missing()
        try:
            deleted = await services(request).courses.delete_lesson(me, await _who(request, me), course_id, lesson_id)
        except Rejected as refusal:
            return refused(request, message(refusal.code))
        if not deleted:
            raise _missing()
        return redirect(f"{PATH}/{course_id}/edit?notice=saved")

    @post("/courses/{course_id:str}/lessons/{lesson_id:str}/move", status_code=200)
    async def move_lesson(self, request: Request, course_id: str, lesson_id: str) -> Response | Template:
        direction = _text(await request.form(), "direction")
        me = await _author(request)
        if me is None:
            raise _missing()
        try:
            moved = await services(request).courses.move_lesson(
                me, await _who(request, me), course_id, lesson_id, "up" if direction == "up" else "down")
        except Rejected as refusal:
            return refused(request, message(refusal.code))
        if not moved:
            raise _missing()
        return redirect(f"{PATH}/{course_id}/edit?lesson={lesson_id}&notice=saved")

    @post("/courses/{course_id:str}/lessons/{lesson_id:str}/content", status_code=200)
    async def save_content(self, request: Request, course_id: str, lesson_id: str) -> Response:
        """The editor's Save button; a refusal answers 422 with the reason."""
        content = _text(await request.form(), "content")
        me = await _author(request)
        if me is None:
            raise _missing()
        try:
            saved = await services(request).courses.save_content(me, await _who(request, me), course_id, lesson_id,
                                                                 content)
        except Rejected as refusal:
            return Response({"error": message(refusal.code)}, status_code=422)
        if not saved:
            raise _missing()
        return Response({"saved": True})

    @post("/courses/{course_id:str}/import", status_code=200)
    async def import_pdf(self, request: Request, course_id: str) -> Response | Template:
        """Start importing an uploaded PDF into the course; a refusal shows on the edit page."""
        upload = (await request.form()).get("pdf")
        me = await _author(request)
        if me is None:
            raise _missing()
        try:
            if not hasattr(upload, "read"):
                raise Rejected("not_pdf")
            started = await services(request).imports.start(me, await _who(request, me), course_id,
                                                            upload.filename or "", await upload.read())
        except Rejected as refusal:
            return await self._edit(request, course_id, message(refusal.code))
        if started is None:
            raise _missing()
        return _edit_address(course_id, "import_started")

    @get("/courses/{course_id:str}/import/status")
    async def import_status(self, request: Request, course_id: str) -> Template:
        """The import card's status; the page polls it while the job runs and reloads when it ends."""
        me = await _author(request)
        found = await services(request).courses.view(me, course_id) if me else None
        if found is None or found.course.owner_id != me:
            raise _missing()
        view = present.import_view(await services(request).imports.latest(me, course_id), f"{PATH}/{course_id}")
        response = page(request, "academy_import_region.html", importing=view)
        if htmx(request) and view is not None and not view["polling"]:
            response.headers["HX-Refresh"] = "true"
        return response

    @post("/courses/{course_id:str}/images", status_code=200)
    async def add_image(self, request: Request, course_id: str) -> Response:
        """The editor's picture upload, answered in the shape its image tool reads."""
        upload = (await request.form()).get("image")
        me = await _author(request)
        if me is None:
            raise _missing()
        try:
            if not hasattr(upload, "read"):
                raise Rejected("not_image")
            added = await services(request).courses.add_image(me, course_id, await upload.read())
        except Rejected as refusal:
            return Response({"success": 0, "error": message(refusal.code)})
        if added is None:
            raise _missing()
        return Response({"success": 1, "file": {"url": f"/academy/images/{added}"}})

    @get("/images/{image_id:str}")
    async def image(self, request: Request, image_id: str) -> Response:
        me = await _author(request)
        found = await services(request).courses.media(me, image_id, "image") if me else None
        if found is None:
            raise not_found("picture")
        return Response(found[1].read_bytes(), media_type=found[0], headers={"content-disposition": "inline"})

    # The one route that takes a large body; the megabyte on top is the form around the file.
    @post("/courses/{course_id:str}/videos", status_code=200,
          request_max_body_size=(MAX_VIDEO_MB + 1) * 1024 * 1024)
    async def add_video(self, request: Request, course_id: str) -> Response:
        me = await _author(request)
        if me is None:
            raise _missing()
        upload = (await request.form()).get("video")
        try:
            if not hasattr(upload, "file"):
                raise Rejected("not_video")
            added = await services(request).courses.add_video(me, course_id, upload.file)
        except Rejected as refusal:
            return Response({"error": message(refusal.code)}, status_code=422)
        if added is None:
            raise _missing()
        return Response({"url": f"/academy/videos/{added}"})

    @get("/videos/{video_id:str}")
    async def video(self, request: Request, video_id: str) -> Response:
        me = await _author(request)
        found = await services(request).courses.media(me, video_id, "video") if me else None
        if found is None:
            raise not_found("video")
        return ranged(found[1], found[0], request.headers.get("range", ""))

    async def _topic_panel(self, request: Request, course_id: str, topic_id: str = "", title: str | None = None,
                           error: str = "") -> Response | Template:
        me = await _author(request)
        found = await services(request).courses.view(me, course_id) if me else None
        if found is None or found.course.owner_id != me:
            raise _missing()
        if not present.page(found, "").editable:
            return refused(request, message("not_editable"))
        base = f"{PATH}/{course_id}/topics"
        if not topic_id:
            return panel(request, "Add topic", base, present.topic_fields(title or ""), "Add topic", "la-plus",
                         error=error)
        topic = next((topic for topic in found.topics if topic.id == topic_id), None)
        if topic is None:
            raise not_found("topic")
        return panel(request, "Rename topic", f"{base}/{topic_id}",
                     present.topic_fields(topic.title if title is None else title, "edit-topic"), "Save topic",
                     "la-save", error=error)

    @get("/courses/{course_id:str}/topics/new")
    async def new_topic(self, request: Request, course_id: str) -> Response | Template:
        return await self._topic_panel(request, course_id)

    @get("/courses/{course_id:str}/topics/{topic_id:str}/edit")
    async def edit_topic(self, request: Request, course_id: str, topic_id: str) -> Response | Template:
        return await self._topic_panel(request, course_id, topic_id)

    @post("/courses/{course_id:str}/topics", status_code=200)
    async def add_topic(self, request: Request, course_id: str) -> Response | Template:
        title = _text(await request.form(), "title")
        me = await _author(request)
        if me is None:
            raise _missing()
        try:
            added = await services(request).courses.add_topic(me, await _who(request, me), course_id, title)
        except Rejected as refusal:
            return await self._topic_panel(request, course_id, title=title, error=message(refusal.code))
        if added is None:
            raise _missing()
        return go(request, f"{PATH}/{course_id}/edit?notice=saved")

    @post("/courses/{course_id:str}/topics/{topic_id:str}", status_code=200)
    async def rename_topic(self, request: Request, course_id: str, topic_id: str) -> Response | Template:
        title = _text(await request.form(), "title")
        me = await _author(request)
        if me is None:
            raise _missing()
        try:
            changed = await services(request).courses.rename_topic(me, await _who(request, me), course_id, topic_id,
                                                                   title)
        except Rejected as refusal:
            return await self._topic_panel(request, course_id, topic_id, title, message(refusal.code))
        if not changed:
            raise _missing()
        return go(request, f"{PATH}/{course_id}/edit?notice=saved")

    @post("/courses/{course_id:str}/topics/{topic_id:str}/delete", status_code=200)
    async def delete_topic(self, request: Request, course_id: str, topic_id: str) -> Response | Template:
        me = await _author(request)
        if me is None:
            raise _missing()
        try:
            deleted = await services(request).courses.delete_topic(me, await _who(request, me), course_id, topic_id)
        except Rejected as refusal:
            return refused(request, message(refusal.code))
        if not deleted:
            raise _missing()
        return redirect(f"{PATH}/{course_id}/edit?notice=saved")

    @post("/courses/{course_id:str}/topics/{topic_id:str}/move", status_code=200)
    async def move_topic(self, request: Request, course_id: str, topic_id: str) -> Response | Template:
        direction = _text(await request.form(), "direction")
        me = await _author(request)
        if me is None:
            raise _missing()
        try:
            moved = await services(request).courses.move_topic(
                me, await _who(request, me), course_id, topic_id, "up" if direction == "up" else "down")
        except Rejected as refusal:
            return refused(request, message(refusal.code))
        if not moved:
            raise _missing()
        return redirect(f"{PATH}/{course_id}/edit?notice=saved")


PAGES = [CourseController]
