# Academy phase 6: Admin oversight

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Admin sees every course (author, status, lessons, learners, rating), can unpublish or republish a course, sees each course's learners with their progress and its comments, sees each staff member's courses on the person page, and gets Academy numbers on the dashboard.

**Architecture:** The `academy` module gains an Admin-only `AdminController` (permission `manage_academy`, not in the staff set), an `AdminService`, one new column (`academy_course.locked`, migration 0022) and a `LearningReport` contract in `app/module.py`, which Staff Learning's person page reads (replacing its "Courses" placeholder). Modules still never import each other: `installed.py` builds the Academy first and hands its report to Staff Learning.

**Tech Stack:** Litestar, SQLAlchemy, hand-written Alembic migration, Jinja, ui_kit macros, pytest.

**Spec:** [docs/academy/design.md](../design.md), section "Admin" and phase 6 of "Phases".

## Global Constraints
- Admin pages require `Permission.MANAGE_ACADEMY = "manage_academy"`; it is NOT added to `STAFF_ALLOWED` in `app/auth.py`, so staff get 403 and the Admin (everything allowed) gets in. The Admin has no participant id and never uses the staff pages.
- TEXT columns for strings; the new column is a Boolean `locked` (default false, `server_default` false in the migration so existing rows upgrade).
- **Admin unpublish** sets the course to `draft` and `locked = True`; while locked the author cannot publish it (`Rejected("locked")`, message "An administrator unpublished this course. Ask them to republish it."). **Republish** clears `locked` and sets `published`. Enrolled learners keep access after an unpublish (as for an author unpublish). Both actions are audited with the Admin's username as actor and the course title as target.
- Comments and rater names, and learners' names and progress, are shown to the Admin only on the Admin pages and the person page; no staff page changes.
- The `LearningReport` contract lives in `app/module.py`; Staff Learning receives it in `build` and never imports the Academy.
- Modules never import each other; the Academy imports only `app.module`, `service_kit`, `ui_kit`, `ai_kit`. Escape all output; every POST form carries the hidden `_csrf_token`.
- README updated; the owner wants the phase in ONE commit (implementers commit per task, the controller squashes); linear history; Sonnet-only subagents.
- Baseline: ui_kit 97, ai_kit 114 (2 skipped), application 1018 (12 skipped). Existing tests change only where this plan says so.

## Review Focus
- Staff cannot open any Admin Academy page or post to its routes (403); a signed-out request goes to login.
- A course the Admin unpublished cannot be republished by its author (message, nothing changes), is absent from the Catalog, and stays readable to enrolled learners; Republish restores it to the Catalog.
- Unpublish and republish on an unknown course id give 404; repeating them is harmless.
- Learner names and progress are right on the course detail page (state labels incl. Completed and Left) and on the person page; a deleted or disabled learner shows as "Former staff member".
- The person page for a staff member with no courses shows an empty state, not an error; the dashboard section shows correct counts with and without data.
- Migration 0022 upgrades and downgrades cleanly and existing courses are not locked.
- The changed phase-1 test (Admin menu now has Academy) and the changed staff learning test (Courses placeholder text) still pin what they should.

## Rulings
- **Domain tag: not built.** It needs the Academy to read Staff Learning's domains while Staff Learning reads the Academy's report (a circular build) and nothing consumes it yet; leave it undesigned and record that in the design's "Domains" section.
- **Admin course detail** (not named in the design) is added because the design asks the Admin to see learners' progress and the comments, and the list alone cannot show them.
- **Admin menu:** group "Academy" with one entry **Courses** (`/academy/admin/courses`).
- **Audit labels:** `course.admin_unpublish` "Unpublished course (Admin)", `course.admin_republish` "Republished course (Admin)".
- **Completions on the dashboard** count enrolments (any state except Left) whose course is derived Completed.

---

### Task 1: `locked`, `AdminService` and the report contract

**Files:**
- Create: `application/app/modules/academy/admin/__init__.py`, `admin/service.py`, `application/migrations/versions/0022_academy_course_locked.py`
- Modify: `application/app/module.py` (add `CourseProgress`, `LearningReport`, and an optional `Module.learning_report` is NOT needed: the contract is passed in `build`), `application/app/modules/academy/models.py` (`Course.locked`), `repository.py` (queries below), `errors.py`, `courses/service.py` (`publish` refuses when locked), `application/tests/test_startup.py` (0022 up/down), `application/tests/academy/conftest.py` (an `AdminService` fixture)
- Test: `application/tests/academy/test_admin.py`; one added test in `test_courses.py`

**Interfaces:**
- Produces in `app/module.py`: frozen dataclass `CourseProgress(title: str, author: str, state: str, done: int, total: int)` (`state` is one of "Enrolled", "In progress", "Paused", "Completed", "Left") and `LearningReport` (Protocol) with `async def courses_of(self, participant_id: str) -> list[CourseProgress]` (newest enrolment first; every enrolment of that learner including left ones).
- Produces repository queries: `all_courses() -> list[Course]` newest first; `enrolments_for_course(course_id) -> list[Enrolment]` (any state); `enrolments_all(learner_id) -> list[Enrolment]` (any state, newest first); `done_counts` already exists; `lessons_of` already exists.
- Produces `AdminService(repository, audit, exams)` with:
  - `async def courses() -> list[AdminCourse]`; frozen `AdminCourse(course: Course, author: str, lessons: int, learners: int, rating: Summary)` (`Summary` from `ratings/service.py`; `learners` counts active enrolments; `author` from `exams.staff_members()` else "Former staff member")
  - `async def detail(course_id: str) -> AdminDetail | None`; frozen `AdminDetail(course: Course, author: str, lessons: list[Lesson], learners: list[LearnerRow], comments: list[CommentRow], rating: Summary)` with `LearnerRow(name: str, state: str, done: int, total: int)` (all enrolments incl. left, state labels as in `learning.service.label`, "Left" for `unenrolled`) and `CommentRow(name: str, stars: int, comment: str, when: datetime)` (course ratings newest first)
  - `async def unpublish(who: str, course_id: str) -> Course | None` and `async def republish(who: str, course_id: str) -> Course | None` (`None` for an unknown course; idempotent)
  - `async def overview() -> Overview`; frozen `Overview(courses: int, published: int, learners: int, completions: int)` (learners = active enrolments; completions per the Rulings)
  - `async def courses_of(participant_id: str) -> list[CourseProgress]` (implements `LearningReport`)
- Changes `Course` model: `locked: Mapped[bool]` Boolean default False. Changes `CourseService.publish`: raises `Rejected("locked")` when the course is locked (after the ownership check). Message added: `locked` as in the Global Constraints.

- [ ] **Step 1: Write the failing tests.** In `test_admin.py` (service level), one behaviour each:
  - `test_courses_lists_every_course_with_author_lessons_learners_and_rating`
  - `test_unpublish_hides_the_course_and_locks_it_and_republish_restores_it` (status, locked, Catalog membership via `CourseService.catalog`)
  - `test_an_author_cannot_republish_a_locked_course` (in `test_courses.py`: `Rejected("locked")`, unchanged) and `test_unpublish_and_republish_are_idempotent_and_unknown_ids_give_none`
  - `test_an_unpublished_course_keeps_its_enrolled_learners_access` (`CourseService.view` for an enrolled learner still returns it)
  - `test_detail_shows_learners_with_state_and_progress_including_completed_and_left`
  - `test_detail_lists_course_comments_newest_first_with_names_and_former_staff_fallback`
  - `test_detail_for_an_unknown_course_is_none`
  - `test_courses_of_lists_a_learners_enrolments_with_state_author_and_progress` (and an empty list for someone with none)
  - `test_overview_counts_courses_published_learners_and_completions` (also all zeros when empty)
  - `test_admin_actions_are_audited_with_the_admin_as_actor`
  - In `test_startup.py`: `test_upgrading_to_head_adds_the_academy_course_locked_column` (to `0022`; existing rows have `locked` false; downgrade to `0021` removes it).
- [ ] **Step 2: Run** `cd application && ../.venv/bin/python -m pytest tests/academy tests/test_startup.py tests/test_text_columns.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the model column, migration `0022` (`op.add_column` with `server_default=sa.false()`, `nullable=False`; use `op.batch_alter_table` where SQLite needs it, as the older migrations do; `down_revision = "0021"`), repository queries, contract, message, `CourseService.publish` guard and `AdminService`. Reuse `learning.service.label` and `ratings.service.Summary`/`RatingService.summaries` rather than re-deriving them.
- [ ] **Step 4: Run** the same command. Expected: PASS; then all of `tests/academy`: PASS.
- [ ] **Step 5: Commit** as `feat: add Academy Admin queries and the learning report` with the attribution line the session gives; README is left to Task 2.

### Task 2: Admin pages, person page, dashboard, wiring, docs

**Files:**
- Create: `application/app/modules/academy/web/admin.py` (`AdminController`), `presenters/admin.py`, `templates/academy_admin_courses.html`, `templates/academy_admin_course.html`, `application/app/modules/academy/permissions.py` (add `MANAGE_ACADEMY`)
- Modify: `academy/__init__.py` (build takes nothing new but exposes the report: `build(...) -> Module` and a second returned or attached object, see below; Admin `navigation`, audit labels, dashboard section, register the controller), `academy/services.py` (add `admin`), `application/app/installed.py` (build the Academy before Staff Learning, keep the module list order, pass the report), `application/app/modules/staff_learning/__init__.py` (+ `services.py`, `web/admin.py`, `presenters/`, `templates/learning_person.html`: show the person's courses from the contract), `README.md`, `docs/academy/design.md` (status; Domains: not built), `docs/architecture.md`
- Test: `application/tests/academy/test_admin_web.py`; update `application/tests/academy/test_menu.py::test_the_admin_menu_and_dashboard_have_no_academy` (the Admin menu now has Academy: assert the menu has `/academy/admin/courses` and the staff-only entries `/academy/created` etc. are absent from the Admin menu) and `application/tests/staff_learning/test_admin_web.py` (the `COURSES` placeholder text becomes "This person has not enrolled in any course yet.")

**Interfaces:**
- Consumes: `AdminService` and `LearningReport` (Task 1), the Academy's `Services`, helpers in `academy/web/common.py` (`text`), `post_button` in `academy_actions.html`, `ui_kit` table/card/badge macros.
- How the report reaches Staff Learning: `academy.build(...)` returns the `Module`; give `Module` no new field. Instead add to `academy/__init__.py` a small function `report(module: Module) -> LearningReport` that returns `module.state["academy"].admin` (the `AdminService`), and in `installed.py` call it; `staff_learning.build(settings, resources, *, exams, requirements, learning: LearningReport)` stores it in its `Services` (`learning`).
- Produces routes, all guarded `require(Permission.MANAGE_ACADEMY, "academy")`:
  - `GET /academy/admin/courses`: table of every course: title linking to the detail page, author, status badge (Draft, Published, and "Unpublished by Admin" when locked), lessons, learners, rating text, action **Unpublish** (published courses) or **Republish** (locked courses) as a POST button; empty state "No courses have been created yet."
  - `GET /academy/admin/courses/{id}`: course title, author, status, description; a Learners table (name, state badge, `done of total`); a Ratings card with the average and every comment (name, stars, comment, date; line breaks kept, escaped); the lesson list (titles only); 404 for an unknown id.
  - `POST /academy/admin/courses/{id}/unpublish` and `/republish`: redirect 303 to the detail page with `?notice=unpublished|republished` ("Course unpublished.", "Course republished."); 404 for an unknown id.
  - Admin menu: `navigation=(("Courses", "/academy/admin/courses", "la-graduation-cap"),)` under the module's group "Academy".
  - Dashboard section "Academy": tiles Courses (total, published as the hint or a second tile), Learners, Completions from `AdminService.overview()`.
  - Audit labels per the Rulings.
  - Person page (`/learning/staff/{id}`): the "Courses" card shows a table (course, author, state badge, `done of total`) from `learning.courses_of(participant_id)`; with none, the empty state "This person has not enrolled in any course yet."

- [ ] **Step 1: Write the failing web tests** in `test_admin_web.py`, using the fixtures and helpers of the other academy web tests (staff `sam` author, `kim` learner, the Admin sign-in `as_admin`, the CSRF post helper):
  - `test_the_admin_sees_every_course_with_author_status_learners_and_rating`
  - `test_the_admin_unpublishes_a_course_and_it_leaves_the_catalog_and_the_author_cannot_republish_it` (author publish POST shows the `locked` message, status 200, course still draft)
  - `test_the_admin_republishes_and_the_course_returns_to_the_catalog`
  - `test_an_enrolled_learner_keeps_the_unpublished_course`
  - `test_the_admin_course_detail_shows_learners_progress_and_comments_with_names`
  - `test_unknown_course_ids_give_404_on_the_admin_routes`
  - `test_staff_get_403_on_every_admin_academy_route_and_signed_out_requests_go_to_login` (GET list, GET detail, POST unpublish, POST republish)
  - `test_the_admin_menu_has_academy_courses_and_the_staff_menu_does_not` 
  - `test_the_admin_dashboard_shows_the_academy_numbers_with_and_without_data`
  - `test_the_person_page_lists_the_persons_courses_with_state_and_progress` (in `tests/staff_learning/test_admin_web.py` or the academy file: enrolled, completed and left courses; and the empty state)
  - `test_admin_course_actions_appear_in_the_audit_log_with_labels`
  - `test_titles_comments_and_names_are_escaped_on_the_admin_pages`
- [ ] **Step 2: Run** `cd application && ../.venv/bin/python -m pytest tests/academy tests/staff_learning -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the controller, presenters, templates and wiring; follow `staff_learning/web/admin.py` and the earlier academy controllers for forms, notices, CSRF and 404; reorder module construction in `installed.py` (Academy before Staff Learning) without changing the order of the returned list; update the two existing tests as stated.
- [ ] **Step 4: Run** the full suites: ui_kit, ai_kit, and the application suite once in the background (`-p no:warnings > /tmp/app-suite.txt`, about four minutes; read the tail). Expected: ui_kit 97, ai_kit 114 (2 skipped), application 1018 plus the new tests, 12 skipped, no failures.
- [ ] **Step 5: README and docs.** README: the Admin's Academy Courses pages (list, detail, unpublish/republish and the lock), the person page's Courses card, the dashboard numbers, the Academy row; design status "All six phases built"; design Domains section: the domain tag is not built and why.
- [ ] **Step 6: Commit** as `feat: let the Admin oversee Academy courses and learners` with the attribution line the session gives. Report the commit and test counts.
