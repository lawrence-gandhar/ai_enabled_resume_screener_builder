# Academy phase 4: enrolment and progress

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A staff member enrols in a published course from the Catalog, starts, pauses, resumes and leaves it, marks lessons done, and follows their progress in **My Learning** and on the course page.

**Architecture:** The `academy` module gains two tables (`academy_enrolment`, `academy_lesson_progress`, migration 0020), an `EnrolmentService`, and learning controls on the course page, the Catalog and a real **My Learning** page. Access widens again: an enrolled learner keeps reading a course (and its resources) after the author unpublishes it; a course with enrolled learners cannot be deleted. The module identifies the learner through `ExamGateway` only, as in phases 2 and 3.

**Tech Stack:** Litestar, SQLAlchemy, hand-written Alembic migration, Jinja, ui_kit macros, pytest.

**Spec:** [docs/academy/design.md](../design.md), sections "Learning", "Courses", "Rules for data", "Security" and phase 4 of "Phases".

## Global Constraints
- TEXT columns for strings; IDs from `service_kit.columns.new_id`; the learner is a participant ID stored as plain text (no cross-module foreign key). `course_id` and `enrolment_id` may be real foreign keys (same module) with `ondelete="CASCADE"`; code still deletes children explicitly so SQLite behaves like PostgreSQL. `lesson_id` in progress rows is plain TEXT.
- A learner only ever reads or changes their own enrolment; all service methods take the learner id from the session, never from the form. A lesson id that is not in the given course is treated as missing.
- An author cannot enrol in their own course; only a **published** course can gain an enrolment (new or re-enrol).
- Enrolment states stored: `enrolled`, `in_progress`, `paused`, `unenrolled`. **Completed** is derived: the enrolment is active (not paused, not unenrolled) and the course has at least one lesson and every current lesson is done. Percentage = done lessons / lessons now in the course (0 when the course has none; never a division error).
- Unenrolling keeps the progress rows; enrolling again restores them (state `in_progress` when any lesson is done, else `enrolled`).
- Modules never import each other; the Academy imports only `app.module`, `service_kit`, `ui_kit`, `ai_kit`. Escape all output; every POST form carries the hidden `_csrf_token`.
- README updated; the owner wants the phase in ONE commit (implementers commit per task, the controller squashes); linear history; Sonnet-only subagents.
- Baseline: ui_kit 97, ai_kit 114 (2 skipped), application 942 (12 skipped). Existing tests change only where this plan says so.

## Review Focus
- One learner cannot see or change another's enrolment or progress; the learner id is never taken from the form or URL.
- An enrolled learner can still open the course page and download its resources after the author unpublishes it; after unenrolling they lose that access (a published course stays readable to everyone).
- A lesson id from another course is refused; marking done twice is harmless; undo works.
- Enrolling twice does not create a second row or fail with a 500; re-enrolling after leaving restores the earlier progress; an unpublished course cannot be enrolled in.
- Pause only from in progress, resume only from paused, start only from enrolled, a paused learner cannot mark lessons, and a completed course cannot be paused.
- Deleting a lesson removes its progress; adding a lesson lowers the percentage and a finished course is no longer shown as Completed; an emptied course shows 0 % without an error.
- A course with enrolled learners cannot be deleted (message, nothing removed); once everyone has left it can be, and its enrolment history goes with it.
- The Admin (no participant id) sees empty My Learning and gets 404 on every learning route.

## Rulings
- **Own course:** authors cannot enrol in their own course (they use the read-only view).
- **Marking a lesson done** while `enrolled` starts the course automatically; while `paused` it is refused with "Resume the course before marking lessons done."
- **Audit:** `enrolment.enrol` "Enrolled in course", `enrolment.start` "Started course", `enrolment.pause` "Paused course", `enrolment.resume` "Resumed course", `enrolment.unenrol` "Left course"; target is the course title, actor label is the learner's name as in phase 3. Lesson marks are data, not audited.
- **Catalog** now also shows learners (active enrolments) and an **Enrol** button, or an "Enrolled" label with a link to the course when already enrolled. Ratings arrive in phase 5.
- **Deleting a course** is refused while any active enrolment exists (`has_learners`); deleting it otherwise also deletes all enrolment and progress rows of the course.

---

### Task 1: Tables, `EnrolmentService` and the wider access rules

**Files:**
- Create: `application/app/modules/academy/learning/__init__.py`, `learning/service.py`, `application/migrations/versions/0020_academy_enrolments.py`
- Modify: `application/app/modules/academy/models.py` (add `Enrolment`, `LessonProgress`), `repository.py`, `errors.py`, `courses/service.py` (`view`, `delete`), `resources/service.py` (`visible`), `application/tests/test_startup.py` (0020 upgrade/downgrade)
- Test: `application/tests/academy/test_learning.py` (service level; extend `tests/academy/conftest.py` with an `EnrolmentService` fixture), additions to `test_courses.py` and `test_resources.py` for the widened rules

**Interfaces:**
- Produces models: `Enrolment(id, learner_id, course_id, state, created_at, updated_at)` table `academy_enrolment` with a unique constraint on `(learner_id, course_id)` and an index on `learner_id`; `LessonProgress(id, enrolment_id, lesson_id, created_at)` table `academy_lesson_progress` with a unique constraint on `(enrolment_id, lesson_id)`.
- Produces repository queries: `active_enrolment(learner_id, course_id) -> Enrolment | None` (state not `unenrolled`); `enrolment(learner_id, course_id) -> Enrolment | None` (any state); `enrolments_of(learner_id) -> list[Enrolment]` (active, newest first); `done_lesson_ids(enrolment_id) -> set[str]`; `done_counts(enrolment_ids: list[str]) -> dict[str, int]`; `learner_counts(course_ids: list[str]) -> dict[str, int]` (active enrolments per course); `has_learners(course_id) -> bool`; `resource_in_enrolled_course(learner_id, resource_id) -> bool` (a lesson of a course the learner is actively enrolled in uses it). `delete_course` also deletes the course's enrolments and progress rows; `delete_lesson` also deletes that lesson's progress rows (both in the same transaction as today).
- Produces `EnrolmentService(repository, audit)` with `learner_id` first and `who` second on every method that changes data; each returns the updated `Enrolment` or `None` when the course, enrolment or lesson does not exist for that learner:
  - `async def enrol(learner_id, who, course_id) -> Enrolment | None` (new, or re-activation of an `unenrolled` row; already active is returned unchanged); `Rejected("own_course")`, `Rejected("not_published")`
  - `async def start(...)`, `pause(...)`, `resume(...)`, `unenrol(...)` taking `(learner_id, who, course_id)`; invalid transition raises `Rejected("bad_state")`; `pause` also raises it when the course is derived Completed
  - `async def mark(learner_id, course_id, lesson_id, done: bool) -> Enrolment | None` (idempotent; auto-starts from `enrolled`; `Rejected("paused")` when paused)
  - `async def mine(learner_id) -> list[LearningRow]` where `LearningRow` is a frozen dataclass `(course: Course, enrolment: Enrolment, done: int, total: int, label: str)`
  - `async def progress(learner_id, course_id) -> Progress | None` where `Progress` is frozen `(enrolment: Enrolment, done_ids: frozenset[str], done: int, total: int, label: str)`; `None` unless actively enrolled
  - `async def learner_counts(course_ids: list[str]) -> dict[str, int]`; `async def enrolled_course_ids(learner_id) -> set[str]`
  - module function `label(state: str, done: int, total: int) -> str` returning `"Enrolled"`, `"In progress"`, `"Paused"` or `"Completed"` per the Global Constraints.
- Changes `CourseService.view(owner_id, course_id)`: also returns the course when the person has an active enrolment in it. Changes `CourseService.delete`: raises `Rejected("has_learners")` when `has_learners` (after the ownership check). Changes `ResourceService.visible(owner_id, resource_id)`: also true when `resource_in_enrolled_course`.
- Messages added to `errors.py` (code: text): `own_course` "You cannot enrol in your own course."; `not_published` "This course is not open for enrolment."; `bad_state` "That is not possible in the course's current state."; `paused` "Resume the course before marking lessons done."; `has_learners` "Learners are enrolled in this course. Unpublish it instead."

- [ ] **Step 1: Write the failing tests.** In `test_learning.py`, one behaviour per test:
  - `test_enrol_creates_an_enrolled_course_listed_in_my_learning`
  - `test_enrolling_twice_keeps_one_enrolment`
  - `test_an_author_cannot_enrol_in_their_own_course_nor_anyone_in_a_draft_or_unpublished_course`
  - `test_start_pause_resume_follow_the_allowed_transitions_only` (parametrize the invalid ones, `bad_state`)
  - `test_marking_a_lesson_starts_the_course_and_is_idempotent_and_undoable`
  - `test_a_paused_learner_cannot_mark_lessons`
  - `test_a_lesson_from_another_course_is_refused_for_marking`
  - `test_completed_is_derived_when_every_lesson_is_done_and_a_new_lesson_lowers_the_percentage`
  - `test_a_completed_course_cannot_be_paused`
  - `test_an_empty_course_shows_zero_progress_without_error`
  - `test_unenrol_removes_it_from_my_learning_and_enrolling_again_restores_progress`
  - `test_learners_cannot_see_or_change_each_others_enrolments` (progress/mark/start/pause/resume/unenrol for another learner give `None`)
  - `test_deleting_a_lesson_removes_its_progress`
  - `test_learner_counts_and_enrolled_ids`
  - `test_each_change_is_audited_with_the_actor_label` (the actions in the Rulings; `mark` is not audited)
  In `test_courses.py`: `test_an_enrolled_learner_can_still_view_an_unpublished_course_until_they_leave`, `test_a_course_with_learners_cannot_be_deleted_and_can_once_they_leave` (nothing removed on refusal; after leaving, delete succeeds and removes enrolment and progress rows).
  In `test_resources.py`: `test_a_resource_in_a_course_the_learner_is_enrolled_in_stays_visible_after_unpublish_but_not_after_leaving`.
  In `test_startup.py`: `test_upgrading_to_head_creates_the_academy_enrolment_tables` upgrading to `0020`, checking both tables, the unique constraints, foreign keys with cascade and indexes, then downgrading to `0019`.
- [ ] **Step 2: Run** `cd application && ../.venv/bin/python -m pytest tests/academy tests/test_startup.py tests/test_text_columns.py -q`. Expected: FAIL (new modules, queries, columns and migration missing).
- [ ] **Step 3: Implement** the models, migration `0020` (style of `0019_academy_courses.py`, `down_revision = "0019"`; named unique constraints and foreign keys), repository queries, messages, the `EnrolmentService` (small private helpers for "the learner's active enrolment" and the transition table), and the three changes to existing services. Handle a duplicate-enrol race by catching `IntegrityError` and returning the existing row.
- [ ] **Step 4: Run** the same command. Expected: PASS; then all of `tests/academy`: PASS.
- [ ] **Step 5: Commit** as `feat: store Academy enrolments and progress` with the attribution line the session gives; README is left to Task 2.

### Task 2: Learning pages, wiring, docs

**Files:**
- Create: `application/app/modules/academy/web/learning.py` (`LearningController`), `presenters/learning.py`, `templates/academy_learning.html` (My Learning)
- Modify: `academy/web/staff.py` (remove the placeholder `my_learning` handler; keep `MENU` and the Shelf constants), `academy/web/courses.py` (the view handler adds the learner's context; the course delete handler shows the `has_learners` message by re-rendering the edit page; the Catalog handler adds learner counts and enrol state), `academy/templates/academy_course.html` (learning controls), `academy_catalog.html` (learners column, Enrol button or Enrolled label), `academy/services.py` (add `learning: EnrolmentService`), `academy/__init__.py` (build the service, audit labels, register the controller), `README.md`, `docs/academy/design.md` (status), `docs/architecture.md` only if it names what the Academy owns
- Test: `application/tests/academy/test_learning_web.py`; `test_menu.py` keeps passing unchanged (the empty-state text of My Learning stays); existing `test_courses_web.py` tests keep passing unless a listed change requires an edit

**Interfaces:**
- Consumes: `EnrolmentService` (Task 1), `CourseService.view`, shared helpers in `academy/web/common.py` (`me`, `who`, `text`, not-found helper).
- Produces routes, all guarded `require(Permission.USE_ACADEMY, "academy")`, learner resolved by `me` (`None` for the Admin: empty My Learning, 404 on ids):
  - `GET /academy`: **My Learning** table of the learner's active enrolments (title linking to the course page, author, state label as a badge, progress as `done of total lessons` with a bar and a percentage, actions Open and Leave); empty state text unchanged. Courses the author has since unpublished still appear.
  - `POST /academy/courses/{id}/enrol`, `/start`, `/pause`, `/resume`, `/unenrol`: success redirects 303 to `/academy/courses/{id}?notice=<code>`; a missing/foreign course is 404; a `Rejected` re-renders the course page with the message and status 200. Notice texts: "You are enrolled.", "Course started.", "Course paused.", "Course resumed.", "You left the course.".
  - `POST /academy/courses/{id}/lessons/{lid}/done` and `/undone`: redirect to the course page; `Rejected("paused")` re-renders with the message; a lesson not in the course is 404.
  - The course page (`GET /academy/courses/{id}`): for an active learner shows the state badge, a progress bar and `done of total`, a per-lesson **Mark done** / **Undo** control with a done marker, and the Start, Pause, Resume or Leave buttons valid for the current state; for a non-learner reading a published course (not the author) shows **Enrol**; the author sees no learning controls. The page is reachable by an enrolled learner even if the course is now a draft (a short note says the author has unpublished it).
  - Catalog: adds a Learners column and an **Enrol** POST button, or "Enrolled" with a link when already enrolled; the empty state text is unchanged.
  - Course delete refusal (`has_learners`): the edit page re-renders with the message, status 200; nothing removed.
  - Audit labels per the Rulings.

- [ ] **Step 1: Write the failing web tests** in `test_learning_web.py`, using the fixtures and helpers of `test_courses_web.py` (staff `sam` as author, `kim` as learner, the CSRF post helper, an Admin sign-in):
  - `test_a_learner_enrols_from_the_catalog_and_sees_the_course_in_my_learning`
  - `test_start_pause_resume_and_leave_show_the_right_state_and_buttons`
  - `test_marking_lessons_updates_progress_and_completes_the_course` (state label, `done of total`, percentage on both My Learning and the course page; undo lowers it)
  - `test_a_paused_learner_gets_a_message_instead_of_marking`
  - `test_the_learner_keeps_the_course_and_its_resource_after_the_author_unpublishes_it_but_not_after_leaving` (view page 200 with the unpublished note; resource download 200; after leaving both 404)
  - `test_the_author_cannot_enrol_and_sees_no_learning_controls`
  - `test_a_draft_or_unknown_course_cannot_be_enrolled_in` (404 or the message)
  - `test_one_learner_cannot_touch_another_learners_enrolment` (a second learner's routes give 404 on a course they are not in; and kim's lesson marks never appear for a third user)
  - `test_a_lesson_from_another_course_gives_404_when_marking`
  - `test_a_course_with_learners_cannot_be_deleted_and_the_page_says_why`
  - `test_the_catalog_shows_learners_and_the_enrolled_marker`
  - `test_learning_routes_need_a_sign_in`
  - `test_the_admin_sees_an_empty_my_learning_and_404_on_ids`
  - `test_enrolment_actions_appear_in_the_audit_log_with_labels`
  - `test_titles_and_notes_stay_escaped_on_the_learning_pages`
- [ ] **Step 2: Run** `cd application && ../.venv/bin/python -m pytest tests/academy -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the controller, presenter, templates and wiring; follow `web/courses.py`, `web/resources.py` and their templates for forms, notices, CSRF and error re-rendering; keep handlers thin; reuse `post_button` and the existing badge/progress markup where they fit. Remove the placeholder handler from `web/staff.py` so no route is registered twice.
- [ ] **Step 4: Run** the full suites: ui_kit, ai_kit, and the application suite in the background (`-p no:warnings > /tmp/app-suite.txt`, about four minutes; read the tail). Expected: ui_kit 97, ai_kit 114 (2 skipped), application 942 plus the new tests, 12 skipped, no failures.
- [ ] **Step 5: README and docs.** README: My Learning, enrolling, start/pause/resume/leave, marking lessons, progress, access after unpublish, the delete rule; the Academy row; design status "Phases 1 to 4 built".
- [ ] **Step 6: Commit** as `feat: let staff enrol in Academy courses and track progress` with the attribution line the session gives. Report the commit and test counts.
