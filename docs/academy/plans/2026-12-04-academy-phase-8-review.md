# Academy phase 8: the review workflow

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Courses reach the Course Catalog only after review: authors submit and withdraw, the Admin or an assigned reviewer starts review, approves, requests changes or holds, the Admin unpublishes, republishes, assigns reviewers and sets an availability window; every move is logged and staff see their courses' status, latest feedback and timeline.

**Architecture:** Moves are rows (`academy_status_transition`: action, from status, to status, role, feedback needed); a `ReviewService` applies a move only when a row matches the course's current status and the person's role, and writes the status change and an `academy_review_event` in one transaction guarded by "still in the status I started from". The interim `by_key` moves, the `locked` flag and the authors' Publish/Unpublish buttons are removed. Availability dates (`starts_on`, `ends_on`) join the `in_catalog` flag in one place (the repository's catalog queries). Staff get a **Reviews** menu item; the Admin's existing course page gains Review, Reviewers, Availability and History cards.

**Tech Stack:** Litestar, SQLAlchemy, hand-written Alembic migration, Jinja, ui_kit macros (new `timeline` component), pytest.

**Spec:** [docs/academy/design.md](../design.md), section "Revision 2026-12-04", part "Phase 8: the review workflow in detail" (and Review, Statuses are data); phase 8 of "Phases".

## Global Constraints
- Branch `feature/academy-review` (cut from up-to-date `main`); linear history; the owner wants the phase in ONE commit (implementers commit per task, the controller squashes); Sonnet-only subagents; README updated.
- TEXT columns for strings (Boolean, Integer, Date, DateTime only for flags, sort, dates and times); IDs from `new_id`; no foreign key to other modules; modules never import each other.
- Code never names a status: moves come from transition rows, visibility from `in_catalog`, editing from `author_can_edit`. Seeded status KEYS appear only in `statuses/seed.py` and migration 0024 (to resolve ids).
- Roles: `author` (the course owner), `reviewer` (assigned to that course), `admin`. The Admin acts with roles `{admin, reviewer}`; a staff member acts with `{author}` on their own courses and `{reviewer}` on courses they are assigned to. The author can never be assigned as reviewer.
- A move is allowed only if a transition row matches (action, current status, one of the person's roles). Feedback (trimmed, non-empty) is required when the row says so. Submit also needs at least one lesson. The status change and the event are written in one transaction and applied only if the course is still in the from-status; otherwise `Rejected("bad_action")` and nothing changes.
- Seeded transitions (action; label; from → to; role; feedback required), 15 rows:
  - `submit` "Submit for review": draft, changes_requested, unpublished → submitted; author; no
  - `withdraw` "Withdraw": submitted → draft; author; no
  - `start_review` "Start review": submitted → in_review; reviewer; no
  - `approve` "Approve": submitted, in_review → approved; reviewer; no
  - `request_changes` "Request changes": submitted, in_review → changes_requested; reviewer; yes
  - `hold` "Put on hold": submitted, in_review → on_hold; reviewer; yes
  - `hold` "Put on hold": approved → on_hold; admin; yes
  - `resume_review` "Resume review": on_hold → in_review; reviewer; no
  - `unpublish` "Unpublish": approved → unpublished; admin; yes
  - `republish` "Republish": unpublished → approved; admin; no
- Availability: a course is available when its status has `in_catalog` and `starts_on` is empty or ≤ today and `ends_on` is empty or ≥ today (today = UTC date, from an injectable `today: Callable[[], date]`). The Course Catalog, new enrolments, the course page for non-owners and the resource-download rule for non-enrolled people use it; people already enrolled keep access. End before start is `Rejected("bad_dates")`.
- Editing a course or lessons needs `author_can_edit`; refusal `Rejected("not_editable")`, message "This course cannot be edited in its current status." Author delete needs `author_can_edit` on, `in_catalog` off and no learners.
- An assigned reviewer can read the course and download the resources its lessons use while assigned.
- Escape all output (feedback is user text); every POST form carries the hidden `_csrf_token`. Audit every move, reviewer change and date change with the actor's label and the course title.
- Baseline: run the suites before starting; keep the counts as the floor. Existing tests change only where this plan says.

## Review Focus
- Two people moving the same course at once: exactly one succeeds, one event is written.
- A hand-made POST for a move that has no matching row (wrong status, wrong role, unknown action, an approved course submitted again) is refused and changes nothing, with no event.
- Whitespace-only feedback where feedback is required is refused.
- Feedback and names are escaped in the timeline, the latest-feedback cell and the Admin page (a `<script>` in feedback shows as text).
- A reviewer who is unassigned loses the course page and its resource downloads immediately; the author cannot be assigned; assigning twice is harmless.
- Date window edges: start = today and end = today are both available; end before start is refused; empty dates mean open-ended; a course outside its window is absent from the catalog and cannot be newly enrolled in, but an enrolled learner still reads it.
- Submitting a course with no lessons is refused; submitting from Approved is not offered.
- Migration 0024 upgrades and downgrades on populated data; courses that were `unpublished`+`locked` stay Unpublished.

## Rulings
- `locked` is dropped (design change: phase 8, not 9). Downgrade re-adds it and sets it true for courses in the Unpublished status.
- The Admin's `actor_id` in events is the literal `"admin"` (participant ids are hex UUIDs, so no clash); the timeline shows it as "Admin".
- The author's `Delete` stays but follows the rule above; the Admin's delete arrives in phase 9.
- The Admin dashboard tile "Published courses" keeps its name and still counts courses whose status has `in_catalog` (unchanged from phase 7); it does not look at availability dates.

---

### Task 1: Tables, seeded transitions and migration

**Files:**
- Modify: `application/app/modules/academy/models.py`, `statuses/seed.py`, `application/tests/academy/conftest.py`, `application/tests/test_staff_auth.py` (the `admin` fixture seeds transitions too), `application/tests/test_startup.py`
- Create: `application/migrations/versions/0024_academy_review.py`
- Test: `application/tests/test_startup.py`

**Interfaces:**
- Produces models: `StatusTransition(id, action: str, label: str, from_status_id: str (index), to_status_id: str, role: str, needs_feedback: bool, sort: int)` table `academy_status_transition`; `ReviewEvent(id, course_id: str (index), actor_id: str, action: str, from_status_id: str, to_status_id: str, feedback: str default "", created_at)` table `academy_review_event`; `CourseReviewer(id, course_id: str (index), reviewer_id: str (index))` table `academy_course_reviewer` with a unique constraint on (course_id, reviewer_id). `Course` loses `locked` and gains `starts_on: date | None`, `ends_on: date | None` (nullable Date).
- Produces `SEED_TRANSITIONS: tuple[tuple[str, str, str, str, str, bool, int], ...]` in `statuses/seed.py` as `(action, label, from_key, to_key, role, needs_feedback, sort)`, the 15 rows above in that order. The migration keeps its own copy and resolves keys to ids from `academy_course_status`.
- Conftest `run` fixture and the `admin` fixture in `test_staff_auth.py` insert the transitions after the statuses (resolving keys to ids); expose `ctx.transitions` later (Task 2).

- [ ] **Step 1: Write the failing tests** in `test_startup.py`: `test_upgrading_to_head_adds_review_tables_and_dates_and_drops_locked` (start at `0023` with a course in each of Draft, Approved and a locked Unpublished status; upgrade to `0024`; the three tables exist, the 15 transitions are seeded with correct status ids, `starts_on`/`ends_on` are null, `locked` is gone, statuses unchanged); `test_downgrading_to_0023_restores_locked_for_unpublished_courses`; `test_migration_transition_seed_matches_the_app_seed`.
- [ ] **Step 2: Run** `pytest application/tests/test_startup.py -k "review_tables or 0023 or transition_seed"` — expect FAIL.
- [ ] **Step 3: Implement** the models, seed and migration 0024 (`revision="0024"`, `down_revision="0023"`, `batch_alter_table`, `uuid.uuid4().hex` ids, no app imports). Update the conftest and `admin` fixture. Other academy tests that read `locked` fail until Task 3; say how many.
- [ ] **Step 4: Run** the three tests — expect PASS.
- [ ] **Step 5: Commit** `feat: add the Academy review tables`.

### Task 2: ReviewService

**Files:**
- Create: `application/app/modules/academy/reviews/__init__.py`, `reviews/service.py`, `application/app/modules/academy/clock.py`
- Modify: `repository.py`, `errors.py`, `services.py`, `__init__.py` (build wiring), `application/tests/academy/conftest.py`
- Test: `application/tests/academy/test_reviews.py`

**Interfaces:**
- `clock.py`: `def utc_today() -> date` (the real UTC date).
- Repository additions: `transition(action: str, from_status_id: str, roles: set[str]) -> StatusTransition | None`; `transitions_from(status_id: str) -> list[StatusTransition]` ordered by `sort`; `apply_move(course_id: str, from_status_id: str, event: ReviewEvent) -> bool` (one transaction: `UPDATE academy_course SET status_id=event.to_status_id WHERE id=? AND status_id=from_status_id`; if no row changed return False and add nothing, else add the event and return True); `events_of(course_id) -> list[ReviewEvent]` newest first; `latest_feedback(course_ids: list[str]) -> dict[str, str]` (text of each course's newest event with non-empty feedback; absent if none); `reviewers_of(course_id) -> list[CourseReviewer]`; `is_reviewer(reviewer_id: str, course_id: str) -> bool`; `assigned_course_ids(reviewer_id: str) -> list[str]`; `add_reviewer(course_id, reviewer_id) -> None` (idempotent); `remove_reviewer(course_id, reviewer_id) -> None`.
- `ReviewService(repository, statuses: StatusService, audit, exams: ExamGateway)` with frozen dataclasses `Action(key: str, label: str, needs_feedback: bool)`, `Event(when: datetime, who: str, action_label: str, from_label: str, to_label: str, feedback: str)`, `Reviewer(id: str, name: str)`:
  - `async roles(course: Course, viewer: str | None, admin: bool) -> set[str]`
  - `async actions(course: Course, viewer: str | None, admin: bool) -> list[Action]` (distinct by action key, in `sort` order; for submit the lesson-count check is NOT applied here)
  - `async move(course_id: str, *, viewer: str | None, admin: bool, who: str, action: str, feedback: str = "") -> Course | None` (`None` unknown course; raises `Rejected("bad_action")`, `Rejected("needs_feedback")`, `Rejected("no_lessons")`)
  - `async timeline(course_id: str) -> list[Event]` (names via `exams.staff_members()`, `"Admin"` for actor `"admin"`, `"Former staff member"` otherwise unknown)
  - `async latest_feedback(course_ids: list[str]) -> dict[str, str]`
  - `async reviewers(course_id: str) -> list[Reviewer]`; `async assign(who: str, course_id: str, reviewer_id: str) -> bool` and `async unassign(who: str, course_id: str, reviewer_id: str) -> bool` (False for an unknown course; `assign` raises `Rejected("bad_reviewer")` for the author, an unknown staff id or a non-staff id; both audited as `course.reviewers`)
  - `async assigned_to(reviewer_id: str) -> list[tuple[Course, CourseStatus]]` newest first
  - `async set_dates(who: str, course_id: str, starts_on: date | None, ends_on: date | None) -> Course | None` (raises `Rejected("bad_dates")`; audited `course.dates`)
- Messages in `errors.py`: `bad_action` "That is not possible for this course now.", `needs_feedback` "Write feedback for the author first.", `bad_reviewer` "Choose another staff member as reviewer.", `bad_dates` "The end date cannot be before the start date.". Remove the `locked` message; add `not_editable` "This course cannot be edited in its current status." (used from Task 3). Audit keys per move are `course.<action>`.
- `Services` gains `reviews: ReviewService`; conftest exposes `ctx.reviews`, `ctx.transitions` (ids resolved).

- [ ] **Step 1: Write the failing tests** in `test_reviews.py`: `test_author_can_submit_a_draft_with_lessons_and_it_becomes_submitted`, `test_submit_without_lessons_is_refused`, `test_submit_from_approved_is_refused_and_writes_no_event`, `test_withdraw_returns_a_submission_to_draft`, `test_reviewer_moves_follow_the_transition_rows_start_review_approve_request_changes_hold_resume`, `test_request_changes_and_hold_need_feedback_and_whitespace_does_not_count`, `test_a_staff_member_who_is_not_assigned_cannot_review`, `test_the_author_cannot_use_reviewer_moves_on_their_own_course`, `test_admin_acts_with_admin_and_reviewer_roles_on_any_course`, `test_admin_only_moves_are_refused_to_reviewers` (unpublish, republish, hold from approved), `test_an_unknown_action_is_refused`, `test_two_moves_from_the_same_status_only_one_succeeds` (run the second `apply_move` with the stale from-status; one event only), `test_every_move_writes_one_event_with_actor_from_to_and_feedback_and_is_audited`, `test_timeline_is_newest_first_with_names_admin_and_former_staff_fallback`, `test_latest_feedback_picks_the_newest_non_empty_feedback_per_course`, `test_assign_is_idempotent_and_refuses_the_author_and_unknown_people`, `test_unassign_removes_access_to_reviewer_moves`, `test_assigned_to_lists_a_reviewers_courses_with_status`, `test_set_dates_stores_them_and_refuses_end_before_start_and_accepts_equal_or_empty`, `test_actions_lists_only_what_the_viewer_may_do_in_sort_order_without_duplicates`.
- [ ] **Step 2: Run** `pytest application/tests/academy/test_reviews.py` — expect FAIL.
- [ ] **Step 3: Implement** repository methods, `ReviewService`, `clock.py`, wiring in `services.py` and `__init__.py` `build()` (the service uses the same `StatusService` instance as the others).
- [ ] **Step 4: Run** `pytest application/tests/academy/test_reviews.py` — expect PASS.
- [ ] **Step 5: Commit** `feat: add the Academy review service`.

### Task 3: Retire the interim moves; availability, edit lock and reviewer access

**Files:**
- Modify: `courses/service.py`, `admin/service.py`, `statuses/service.py` (remove `by_key`), `repository.py` (`catalog`, `catalog_visible`, `resource_in_catalog_course` take `today: date`; add `resource_in_reviewed_course(reviewer_id: str, resource_id: str) -> bool`), `learning/service.py`, `resources/service.py` (download rule), `__init__.py` (inject `utc_today`), `presenters/courses.py`, `presenters/admin.py`, `web/courses.py`, `web/admin.py`, `templates/academy_course_edit.html`, `academy_admin_courses.html`, `academy_admin_course.html`, `errors.py`, `tests/academy/` (rewire)
- Test: `application/tests/academy/test_courses.py`, `test_admin.py`, `test_learning.py`, `test_resources.py`, `test_availability.py` (new)

**Interfaces:**
- `CourseService`, `EnrolmentService`, `ResourceService` take `today: Callable[[], date]` (default `utc_today`; tests pass a fixed date). `CourseService.publish` and `unpublish` are deleted. `CourseService.update/add_lesson/update_lesson/delete_lesson/move_lesson` raise `Rejected("not_editable")` unless the course's status has `author_can_edit`; `delete` also requires `in_catalog` off. `CourseService.view(owner_id, course_id)` allows: owner; or available per the window; or an active enrolment; or an assigned reviewer. `AdminService.unpublish/republish` and the `locked` handling are deleted (the Admin moves go through `ReviewService.move`); `AdminCourse`/`AdminDetail` drop lock logic; `Row`/`Detail` presenters drop `action*` fields and `status()` shows the status label and tone only. The author-facing Publish/Unpublish routes and buttons are removed from `web/courses.py` and `academy_course_edit.html`; the Admin list loses inline actions (the Admin course page buttons return in Task 6).
- Download rule: `ResourceService.readable` allows owner, shared, available catalog course use, enrolled-course use, or assigned-reviewer use.

- [ ] **Step 1: Write the failing tests:** `test_availability.py`: `test_a_course_is_in_the_catalog_only_inside_its_window` (start = today, end = today, yesterday/tomorrow edges, empty = open), `test_enrolment_is_refused_outside_the_window_but_an_enrolled_learner_keeps_reading`, `test_the_resource_of_a_course_outside_its_window_is_not_downloadable_by_others`, `test_a_reviewer_can_read_the_course_and_download_its_resources_only_while_assigned`; in `test_courses.py`: `test_editing_needs_author_can_edit_on_the_status` (Submitted and In review refuse update, add/update/delete/move lesson with `not_editable`; Draft, Changes requested, Approved allow), `test_author_delete_needs_an_editable_non_catalog_course_with_no_learners`; `test_publish_and_unpublish_no_longer_exist` (`hasattr` is false). In `test_admin.py` replace the unpublish/republish tests with ones that go through `ReviewService.move` and keep the overview, detail, list and `courses_of` tests; assert `AdminService` has no `unpublish`.
- [ ] **Step 2: Run** `pytest application/tests/academy` — expect FAIL.
- [ ] **Step 3: Implement** as listed. Rewire existing tests that publish a course: add a helper in `conftest.py` `approve(ctx, course_id)` that submits and approves through `ReviewService` (as Admin), and use it where a test needs a catalog course. Remove `by_key` and its callers; grep for `locked` and `by_key` to confirm none remain in `application/app`.
- [ ] **Step 4: Run** `pytest application/tests/academy application/tests/test_startup.py application/tests/test_staff_auth.py` and then the whole application suite — expect PASS at or above baseline.
- [ ] **Step 5: Commit** `feat: gate the Academy catalog on review, dates and edit lock`.

### Task 4: `timeline` component

**Files:**
- Create: `shared/ui_kit/ui_kit/components/timeline/timeline.html`, `timeline.css`
- Modify: `shared/ui_kit/ui_kit/components/__init__.py` or wherever components are registered (follow how `badge` is registered), `shared/ui_kit/tests/test_components.py`
- Test: `shared/ui_kit/tests/test_components.py`

**Interfaces:** macro `timeline(events)` where each event has `when: str`, `who: str`, `title: str`, `detail: str` (feedback; may be empty), `tone: str` (a badge tone). Renders an ordered list; empty list renders nothing. All values escaped; feedback keeps line breaks (`white-space: pre-line`).

- [ ] **Step 1: Write the failing tests:** `test_timeline_renders_each_event_with_who_when_title_and_detail`, `test_timeline_escapes_markup_in_every_field`, `test_timeline_without_events_renders_nothing`, `test_timeline_styles_use_tokens_only` (no hex colours in `timeline.css`).
- [ ] **Step 2: Run** the ui_kit suite for these tests — expect FAIL.
- [ ] **Step 3: Implement** the macro and its own CSS file, registered like the other components.
- [ ] **Step 4: Run** the whole ui_kit suite — expect PASS at or above baseline.
- [ ] **Step 5: Commit** `feat: add the timeline component`.

### Task 5: Staff pages — submit, review and Reviews

**Files:**
- Modify: `web/staff.py` (add `REVIEWS` shelf and the fifth menu item), `web/courses.py`, `presenters/courses.py`, `templates/academy_courses.html` ("Latest feedback" column), `academy_course_edit.html` (Submit/Withdraw buttons from `actions`, History card), `academy_course.html` (reviewer action buttons and feedback box when the viewer has reviewer actions; History card for owner and reviewers), `application/tests/academy/test_menu.py`
- Create: `templates/academy_reviews.html`, `web/reviews.py`
- Test: `application/tests/academy/test_reviews_web.py`

**Interfaces:**
- `staff.REVIEWS = Shelf(f"{PATH}/reviews", "Reviews", "Courses assigned to you for review.", "No course is waiting for your review.", "la-clipboard-check")`; `MENU` order: My Learning, Course Catalog, Create Course, Resources, Reviews.
- Routes: `GET /academy/reviews` (the assigned courses with title, author, status badge, link to the course page); `POST /academy/courses/{course_id}/move` with form fields `action` and `feedback`, available to any staff member, role resolved server-side by `ReviewService.move(viewer=me, admin=False, ...)`; on success redirect back to the page the person came from (edit page for the owner, course page for a reviewer) with a notice; a refusal re-renders that page with `message(code)`; an unknown course or no access is 404.
- Presenters: `Row.feedback: str` (latest feedback or empty); `ActionButton(key, label, needs_feedback)` list on the edit and course pages; `Event` rows → `timeline` events with tone from the to-status (use `StatusService.map()` for tones).

- [ ] **Step 1: Write the failing tests** in `test_reviews_web.py`: `test_reviews_menu_item_shows_for_staff_and_lists_only_assigned_courses_with_status`, `test_reviews_page_is_empty_with_the_message_for_everyone_else`, `test_owner_submits_from_the_edit_page_and_sees_submitted_and_the_history`, `test_owner_cannot_see_review_buttons_and_a_hand_made_approve_post_is_refused_and_changes_nothing`, `test_reviewer_approves_from_the_course_page_and_the_catalog_then_shows_it`, `test_request_changes_without_feedback_shows_the_message_and_keeps_the_status`, `test_create_course_shows_the_latest_feedback_next_to_the_status`, `test_feedback_and_names_are_escaped_in_history_and_feedback_cell` (a `<script>` in feedback appears as text), `test_unassigned_staff_get_404_on_another_course_in_review`, `test_menu_has_five_items_in_order` (update `test_menu.py`).
- [ ] **Step 2: Run** `pytest application/tests/academy/test_reviews_web.py application/tests/academy/test_menu.py` — expect FAIL.
- [ ] **Step 3: Implement** the pages, presenters and the `timeline` import in templates.
- [ ] **Step 4: Run** `pytest application/tests/academy` — expect PASS.
- [ ] **Step 5: Commit** `feat: let staff submit courses and review assigned ones`.

### Task 6: Admin course page

**Files:**
- Modify: `web/admin.py`, `presenters/admin.py`, `templates/academy_admin_course.html`, `academy_admin_courses.html`, `__init__.py` (audit labels), `application/tests/academy/test_admin_web.py`
- Test: `application/tests/academy/test_admin_web.py`

**Interfaces:**
- Admin routes (guard `MANAGE_ACADEMY`, all POST forms carry `_csrf_token`): `POST /academy/admin/courses/{id}/move` (`action`, `feedback`; `ReviewService.move(viewer=None, admin=True, who=actor(request), ...)`), `POST .../reviewers` (`reviewer_id`) and `POST .../reviewers/{reviewer_id}/remove`, `POST .../dates` (`starts_on`, `ends_on` as `YYYY-MM-DD` or empty). Refusals re-render the page with the message; an unknown course is 404; notices via the existing `notice` query value.
- The detail page gains cards: **Review** (status badge, one feedback textarea, one button per available action, each posting `action`), **Reviewers** (current list with Remove; a select of staff who are not the author and not already assigned, with Assign; `exams.staff_members()`), **Availability** (two date inputs and Save), **History** (the `timeline`). The list page shows no inline actions.
- Audit labels in `__init__.py`: `course.submit` "Submitted course", `course.withdraw` "Withdrew course", `course.start_review` "Started course review", `course.approve` "Approved course", `course.request_changes` "Requested course changes", `course.hold` "Put course on hold", `course.resume_review` "Resumed course review", `course.unpublish` "Unpublished course", `course.republish` "Republished course", `course.reviewers` "Changed course reviewers", `course.dates` "Set course dates". Old labels stay for existing history.

- [ ] **Step 1: Write the failing tests:** `test_admin_course_page_shows_review_reviewers_availability_and_history_cards`, `test_admin_approves_a_submitted_course_and_it_reaches_the_catalog`, `test_admin_unpublish_needs_feedback_and_republish_restores_it`, `test_admin_assigns_and_removes_a_reviewer_and_cannot_assign_the_author`, `test_admin_sets_dates_and_an_end_before_the_start_shows_the_message`, `test_admin_move_with_a_wrong_status_is_refused_and_unknown_course_is_404`, `test_staff_get_403_on_every_new_admin_route`, `test_admin_page_escapes_feedback_and_names`, `test_course_list_has_no_inline_actions`.
- [ ] **Step 2: Run** `pytest application/tests/academy/test_admin_web.py` — expect FAIL.
- [ ] **Step 3: Implement** the routes, presenters, template cards and audit labels.
- [ ] **Step 4: Run** `pytest application/tests/academy` and the whole application suite — expect PASS at or above baseline.
- [ ] **Step 5: Commit** `feat: review courses from the Admin course page`.

### Task 7: README, designs and the walk-through

**Files:**
- Modify: `README.md` (Academy sections: the review flow, roles, the Reviews menu item, availability dates, edit lock, migration 0024; correct the Admin "Academy courses" item), `system_designs/academy/data_flow.drawio` (mark `academy_status_transition`, `academy_review_event`, `academy_course_reviewer` as built and add the Reviews menu item and the review loop; keep valid XML; leave the `.bkp` file alone), `docs/academy/design.md` (only if the build forced a change; list it)

- [ ] **Step 1: Update** the README, the drawio file and the design as listed; confirm the README names match the labels in the code.
- [ ] **Step 2: Run** the full suites (ui_kit, ai_kit, application) — expect PASS at or above baseline.
- [ ] **Step 3: Controller walk** (not an implementer step): render the pages from the branch against a throwaway database: create → submit → Admin assigns reviewer and approves → Course Catalog; request changes with feedback → author sees it; dates outside the window hide the course.
- [ ] **Step 4: Commit** `docs: describe the Academy review workflow`.

## Self-review
- Spec coverage: moves as rows, roles, seeded transitions, feedback rules, events and atomic apply (Tasks 1-2); retire `by_key`, `locked`, direct publish; edit lock; author delete rule; availability dates; reviewer access to course and downloads (Task 3); history display (Task 4); staff submit/withdraw, latest feedback, Reviews menu item, reviewer actions (Task 5); Admin Review, Reviewers, Availability, History cards and audit (Task 6); README/diagram (Task 7). Analytics, Category Management and the Course Management list and dropdown are phase 9.
- Types: `Action`, `Event`, `Reviewer`, `ReviewService.move(..., viewer, admin, who, action, feedback)` are used with these names in Tasks 5 and 6; `today: Callable[[], date]` is injected in Task 3 and used by repository queries as a `date` argument.
- Task 3 is the largest; if its implementer reports a split is needed, split along repository/service vs web/templates.
