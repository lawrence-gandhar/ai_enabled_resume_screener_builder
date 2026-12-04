# Academy phase 3: courses

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A staff member creates a course made of ordered lessons (a note, a resource, or both), publishes it, and other staff find it in the Catalog and read it. Enrolment, progress and ratings come in phases 4 and 5.

**Architecture:** The `academy` module gains two tables (`academy_course`, `academy_lesson`, migration 0019), a `CourseService` next to `ResourceService`, and a `CourseController` that takes over **Created Courses** and **Catalog** from the phase 1 placeholders. Resource access widens: a resource is also readable when a lesson of a published course uses it, and a resource used by a lesson cannot be deleted. The module reaches staff identity through `ExamGateway` only, as in phase 2.

**Tech Stack:** Litestar, SQLAlchemy, hand-written Alembic migration, Jinja, ui_kit macros, pytest.

**Spec:** [docs/academy/design.md](../design.md), sections "Courses", "Resources", "Rules for data", "Security" and phase 3 of "Phases".

## Global Constraints
- TEXT columns for strings; IDs from `service_kit.columns.new_id`; the course owner is a participant ID stored as plain text (no cross-module foreign key). A lesson's `course_id` may be a real foreign key (same module) with `ondelete="CASCADE"`; a lesson's `resource_id` is plain TEXT (empty for none).
- Only the author edits a course or its lessons; everyone else gets 404, not 403. Draft courses never show in the Catalog and are 404 to everyone but the author. Staff never reach other modules' tables.
- A lesson needs a title and at least a note or a resource. A lesson may use only one of the author's own resources.
- Notes are plain text, escaped on output (no `|safe`); links keep `target="_blank" rel="noopener noreferrer"` and only validated http/https addresses are used.
- Modules never import each other; the Academy imports only `app.module`, `service_kit`, `ui_kit`, `ai_kit`.
- Existing macros (`page_header`, `card`, `form_field`, `form_actions`, `empty_state`, `badge`) are used where they fit; a new ui_kit piece needs its own folder and CSS.
- README updated; the owner wants the phase in ONE commit (implementers commit per task, the controller squashes); linear history; Sonnet-only subagents.
- Baseline: ui_kit 97, ai_kit 114 (2 skipped), application 905 (12 skipped). Existing tests change only where this plan says so.

## Review Focus
- Draft course: 404 for non-authors by id, absent from Catalog; unpublish hides it again at once.
- A resource used by a lesson of a **published** course is downloadable by a non-owner who could not see it before; after unpublish or deleting the course or lesson it is private again (unless shared).
- Deleting a resource used by any lesson is refused with a message; nothing is removed.
- A lesson id from another course, or a resource id belonging to someone else, is refused (IDOR): the edit/move/delete route checks the lesson belongs to the course in the URL, and add/update refuse a foreign resource.
- Publishing a course without lessons is refused; deleting the last lesson of a published course is refused.
- Lesson order stays correct after add, delete and move; moving the first lesson up or the last down changes nothing and does not fail.
- Notes and titles with markup are escaped; a link-resource lesson opens only its validated address.
- Migration 0019 upgrades and downgrades cleanly; deleting a course removes its lessons.

## Rulings
- **Domain tag deferred.** The design lets a course carry a Staff Learning domain id, but choosing one needs a new cross-module contract and nothing reads it until the Admin reporting phase. It is left to phase 6; record this in the design's "Domains" section.
- **Catalog shows** author, description and lesson count only; learners and rating arrive in phases 4 and 5. Staff do not see their own courses in the Catalog.
- **Viewing a course** (`GET /academy/courses/{id}`) is read-only for everyone including the author (who also gets an Edit link). Enrol buttons arrive in phase 4.
- **Delete a course** is allowed (its lessons go with it); phase 4 adds "refused while someone is enrolled".
- **Admin:** no participant ID, so empty lists and 404 on ids, as in phase 2.
- **Audit:** `course.create` "Created course", `course.update` "Changed course", `course.publish` "Published course", `course.unpublish` "Unpublished course", `course.delete` "Deleted course", `lesson.change` "Changed lessons" (add, edit, move and delete of a lesson); the actor label is the staff name as in phase 2.

---

### Task 1: Tables, `CourseService` and the wider resource rules

**Files:**
- Create: `application/app/modules/academy/courses/__init__.py`, `courses/service.py`, `application/migrations/versions/0019_academy_courses.py`
- Modify: `application/app/modules/academy/models.py` (add `Course`, `Lesson`), `repository.py` (queries below), `errors.py` (messages below), `resources/service.py` (`visible`, `delete`), `application/tests/test_startup.py` (upgrade/downgrade check for 0019)
- Test: `application/tests/academy/test_courses.py` (service level; reuse `tests/academy/conftest.py` fixtures, extending them with a `CourseService` fixture), additions to `tests/academy/test_resources.py` for the widened rules

**Interfaces:**
- Produces models: `Course(id, owner_id, title, description, status, created_at, updated_at)` table `academy_course` (`status` is `"draft"` or `"published"`, default `"draft"`); `Lesson(id, course_id, position, title, note, resource_id)` table `academy_lesson` (`position` Integer, `note` and `resource_id` default `""`; index on `course_id`).
- Produces repository queries: `lesson_counts(course_ids: list[str]) -> dict[str, int]`; `lessons_of(course_id: str) -> list[Lesson]` ordered by position; `resource_in_use(resource_id: str) -> bool` (any lesson uses it); `resource_in_published_course(resource_id: str) -> bool`; `catalog(owner_id: str) -> list[Course]` (published, not owned, newest first); `delete_course(course_id: str)` (lessons and course, one transaction).
- Produces `CourseService(repository, resources, audit)` (`resources` is the `ResourceService`) with, for every method, `owner_id` first and `who` (audit label) second where it changes data:
  - `async def mine(owner_id) -> list[tuple[Course, int]]` newest first with lesson counts
  - `async def catalog(owner_id) -> list[tuple[Course, int]]`
  - `async def view(owner_id, course_id) -> CourseView | None` where `CourseView` is a frozen dataclass `(course: Course, lessons: list[LessonView])` and `LessonView` is `(lesson: Lesson, resource: Resource | None)`; returns `None` unless the person owns the course or it is published
  - `async def create(owner_id, who, title, description) -> Course` (draft); `Rejected("bad_course_title")` for an empty title
  - `async def update(owner_id, who, course_id, title, description) -> Course | None`
  - `async def publish(owner_id, who, course_id) -> Course | None` raising `Rejected("no_lessons")` with no lessons; `async def unpublish(...) -> Course | None`
  - `async def delete(owner_id, who, course_id) -> bool`
  - `async def add_lesson(owner_id, who, course_id, title, note, resource_id) -> Lesson | None` (appended last)
  - `async def update_lesson(owner_id, who, course_id, lesson_id, title, note, resource_id) -> Lesson | None`
  - `async def delete_lesson(owner_id, who, course_id, lesson_id) -> bool` (renumbers the rest; raises `Rejected("last_lesson")` for the last lesson of a published course)
  - `async def move_lesson(owner_id, who, course_id, lesson_id, direction: str) -> bool` (`"up"` or `"down"`; a no-op at either end returns True)
  - Lesson rules: empty title, or neither note nor resource, raises `Rejected("bad_lesson")`; a `resource_id` that is not one of the author's own resources raises `Rejected("bad_resource")`; a lesson id that is not in the given course returns `None`/`False` like a missing one.
- Changes `ResourceService.visible(owner_id, resource_id)`: also returns the resource when `resource_in_published_course` is true. Changes `ResourceService.delete`: raises `Rejected("in_use")` when `resource_in_use` is true (after the ownership check, so a non-owner still just gets `False`), before anything is removed.
- Messages added to `errors.py` (code: text): `bad_course_title` "Give the course a title."; `bad_lesson` "Give the lesson a title and a note or a resource."; `bad_resource` "Choose one of your own resources."; `no_lessons` "Add at least one lesson before publishing."; `last_lesson` "A published course needs at least one lesson. Unpublish it first."; `in_use` "This resource is used in a lesson. Remove it from the lesson first."

- [ ] **Step 1: Write the failing tests.** In `test_courses.py`, one behaviour per test, names as below:
  - `test_create_makes_a_draft_the_author_can_view_and_nobody_else_can`
  - `test_create_refuses_an_empty_title`
  - `test_only_the_author_can_update_publish_unpublish_or_delete` (others get `None`/`False`, course unchanged)
  - `test_lessons_keep_their_order_through_add_delete_and_move` (add three, move the last up, delete the first; titles in order; positions stay consistent)
  - `test_moving_the_first_lesson_up_or_the_last_down_changes_nothing`
  - `test_a_lesson_needs_a_title_and_a_note_or_a_resource`
  - `test_a_lesson_refuses_a_resource_that_belongs_to_someone_else` and `test_a_lesson_accepts_the_authors_own_file_and_link_resources`
  - `test_a_lesson_id_from_another_course_is_not_found` (update, delete and move)
  - `test_publishing_needs_a_lesson_and_the_last_lesson_of_a_published_course_stays` (`no_lessons`, `last_lesson`)
  - `test_catalog_lists_only_published_courses_of_other_people_with_lesson_counts`
  - `test_unpublishing_takes_a_course_out_of_the_catalog_and_hides_it_again`
  - `test_deleting_a_course_deletes_its_lessons`
  - `test_each_change_is_audited_with_the_actor_label` (the actions in the Rulings)
  In `test_resources.py` add:
  - `test_a_resource_used_by_a_published_course_is_visible_and_downloadable_to_others_until_unpublished` (private resource of `a`, lesson in `a`'s published course, `b` can `visible`/`download`; after unpublish `b` gets `None`; shared flag still works independently)
  - `test_a_resource_used_by_a_lesson_cannot_be_deleted` (`Rejected("in_use")`, row and file remain; after the lesson is deleted the delete succeeds)
  In `test_startup.py`: `test_upgrading_to_head_creates_the_academy_course_tables` upgrading to `0019`, checking both tables, their columns (TEXT except `position`, time columns), the `course_id` foreign key with cascade and the index, then downgrading to `0018`.
- [ ] **Step 2: Run** `cd application && ../.venv/bin/python -m pytest tests/academy tests/test_startup.py tests/test_text_columns.py -q`. Expected: FAIL (new modules, columns and migration missing).
- [ ] **Step 3: Implement** the models, migration `0019` (copy the style of `0018_academy_resources.py`, `down_revision = "0018"`; `migrations/env.py` already imports the academy models), repository queries, messages, the `CourseService` (keep each method short; one private helper `_owned_course` for the ownership check and one for lesson-in-course), and the two `ResourceService` changes. Renumber positions to `0..n-1` after delete and swap positions on move, inside one transaction.
- [ ] **Step 4: Run** the same command. Expected: PASS. Then run all of `tests/academy`: PASS.
- [ ] **Step 5: Commit** as `feat: store Academy courses and lessons` with the attribution line the session gives; README is left to Task 2.

### Task 2: Course pages, wiring, docs

**Files:**
- Create: `application/app/modules/academy/web/courses.py` (`CourseController`), `presenters/courses.py`, `templates/academy_courses.html` (Created Courses), `templates/academy_catalog.html`, `templates/academy_course.html` (read-only view), `templates/academy_course_edit.html`
- Modify: `academy/web/staff.py` (remove the placeholder `catalog` and `created` handlers; keep `MENU` and the Shelf constants), `academy/services.py` (add `courses: CourseService`), `academy/__init__.py` (build the service, audit labels, register the controller), `academy/web/resources.py` (a refused delete re-renders the Resources page with the `in_use` message instead of failing), `README.md`, `docs/academy/design.md` (status; Domains section notes the tag is deferred to the Admin phase), `docs/architecture.md` only if it names what the Academy owns
- Test: `application/tests/academy/test_courses_web.py`; `test_menu.py` keeps passing unchanged (empty states for Created Courses and Catalog keep their text)

**Interfaces:**
- Consumes: `CourseService` (Task 1), `ExamGateway.participant_id` and `staff_members()` (as `web/resources.py` uses them: copy its `_me`, `_who`, `_not_found` helpers into a small shared module `academy/web/common.py` used by both controllers rather than duplicating them).
- Produces routes, all guarded `require(Permission.USE_ACADEMY, "academy")`, owner resolved by `_me` (`None` for the Admin: empty lists, 404 on ids):
  - `GET /academy/created`: card of my courses (title linking to the view page, status badge Draft/Published, lessons, actions Edit) plus a **New course** form (title, description) posting to `POST /academy/courses` which redirects 303 to the new course's edit page; a refusal re-renders with the message and status 200. Empty state text unchanged.
  - `GET /academy/catalog`: published courses by others: title linking to the view page, author name (`staff_members()`, else "Former staff member"), description, lesson count. Empty state text unchanged.
  - `GET /academy/courses/{id}`: read-only view: title, author, description, lessons in order with title, note (escaped, line breaks kept), and the resource (file: Download link to `/academy/resources/{rid}/download`; link: Open with `target="_blank" rel="noopener noreferrer"`); the author also sees status and an Edit link. 404 unless owner or published.
  - `GET /academy/courses/{id}/edit` (author only): fields title and description with Save; the lesson list with Move up, Move down, Edit (inline form or link to a lesson edit form on the same page) and Delete per lesson; an **Add lesson** form (title, note, resource select of the author's own resources, with "No resource"); Publish or Unpublish button; Delete course button.
  - `POST /academy/courses/{id}` (update), `/publish`, `/unpublish`, `/delete`; `POST /academy/courses/{id}/lessons` (add), `/lessons/{lid}` (update), `/lessons/{lid}/delete`, `/lessons/{lid}/move` (field `direction` = `up`|`down`). Success redirects 303 to the edit page (delete course goes to `/academy/created?notice=deleted`); a `Rejected` re-renders the edit page with the message from `errors.message` and status 200; a missing or foreign id is 404.
  - Every form carries the hidden `_csrf_token` as in phase 2 and tests post with the CSRF header the other academy tests use.
  - Notices for the Created Courses page: "Course created.", "Course deleted."; for the edit page: "Saved.", "Published.", "Unpublished." (via a `?notice=` code mapped in the presenter, as phase 2 does).
  - Audit labels per the Rulings.

- [ ] **Step 1: Write the failing web tests** in `test_courses_web.py`, using the fixtures and helpers of `test_resources_web.py` (two staff users `sam` and `kim`, the CSRF post helper, an Admin sign-in):
  - `test_a_staff_member_creates_a_course_adds_lessons_and_publishes_it`: create, add a note lesson and a lesson using one of their own resources, publish; the edit page shows both lessons in order and "Published" status.
  - `test_a_draft_is_invisible_to_others_and_published_shows_in_the_catalog`: `kim` gets 404 on the draft's view and edit pages and the Catalog lacks it; after publishing the Catalog lists it with author `Sam` and lesson count, and `kim` can open the view page; `sam`'s own Catalog does not list it.
  - `test_unpublishing_hides_it_again`
  - `test_kim_cannot_edit_publish_delete_or_change_lessons_of_sams_course` (every POST route and the edit page give 404 and nothing changes)
  - `test_a_lesson_resource_can_be_downloaded_by_a_reader_of_the_published_course_only`: `kim` gets 404 on the download while the course is a draft, 200 once it is published, 404 again after unpublish
  - `test_a_resource_used_in_a_lesson_cannot_be_deleted_and_the_page_says_why`
  - `test_publishing_without_lessons_and_deleting_the_last_published_lesson_show_a_message`
  - `test_lesson_order_controls_work` (move down, move up, first-up no-op still 303)
  - `test_a_lesson_cannot_use_somebody_elses_resource_or_belong_to_another_course` (foreign resource id shows the message; lesson id from another course gives 404)
  - `test_notes_and_titles_are_escaped_and_line_breaks_survive` (`<script>x</script>` appears as `&lt;script&gt;`; a two-line note keeps both lines)
  - `test_course_routes_need_a_sign_in`
  - `test_the_admin_sees_empty_course_lists_and_404_on_ids`
  - `test_course_actions_appear_in_the_audit_log_with_labels`
- [ ] **Step 2: Run** `cd application && ../.venv/bin/python -m pytest tests/academy -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the controller, presenter, templates and wiring; follow `web/resources.py` and its templates for forms, notices, CSRF and error re-rendering; keep handlers thin. Remove the placeholder handlers from `web/staff.py` so no route is registered twice, and make the Resources delete refusal render the page with the message.
- [ ] **Step 4: Run** the full suites: ui_kit, ai_kit, and the application suite in the background (`-p no:warnings > /tmp/app-suite.txt`, about four minutes; read the tail). Expected: ui_kit 97, ai_kit 114 (2 skipped), application 905 plus the new tests, 12 skipped, no failures.
- [ ] **Step 5: README and docs.** README: Created Courses and Catalog now work (create, lessons, publish, read), resources used by a published course become readable by its readers, a used resource cannot be deleted; the Academy row; design status "Phases 1 to 3 built". Design "Domains": the tag is deferred to the Admin reporting phase.
- [ ] **Step 6: Commit** as `feat: add Academy courses and the catalog` with the attribution line the session gives. Report the commit and test counts.
