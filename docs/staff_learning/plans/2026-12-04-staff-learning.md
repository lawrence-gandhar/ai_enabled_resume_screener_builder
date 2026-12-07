# Staff Learning Implementation Plan

> Note (2026-12-07): the Domains described below were removed; see the revision in `docs/staff_learning/design.md`. This plan is kept as history.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Every subagent runs on Sonnet.

**Goal:** Staff sign in to the admin app, take and retake tests, review answers, download study material and watch progress per domain, without any past result ever changing.

**Architecture:** A new module `staff_learning` owns domains, study-material visibility and the staff pages. It never imports `interview_management`. It calls an `ExamGateway` protocol defined in `app/module.py` (the same pattern as `RequirementDirectory`) that `interview_management` implements. One composite authenticator and one role-aware permission checker serve admin and staff in the web app.

**Tech Stack:** Python 3.12, Litestar, HTMX templates, SQLAlchemy + Alembic (hand-written), pytest (SQLite), ui_kit components.

**Spec:** [docs/staff_learning/design.md](design.md) and [data flow](../../../system_designs/staff_learning/data_flow.drawio).

**Change from the design (approved 2026-12-04):** the design said the attempt stack moves into `shared/exam_kit`. It cannot: it imports interview_management's own tables. The user chose the gateway contract instead. No `shared/exam_kit` package is created; the one shared helper (`pdf_response`) goes in `service_kit.web`. Update the design doc in Task 9.

## Global Constraints
- Database text columns are `TEXT`, no `String(n)` (`tests/test_text_columns.py` enforces it); IDs are 32-character strings from `service_kit.columns.new_id`.
- Modules never import each other; they share only `app/module.py`, `shared/*`.
- No foreign key to another module's rows (requirements, participants, documents).
- Migrations are hand-written in `application/migrations/versions/`, numbered after `0015`, string revisions, using the helpers in the existing files.
- A result is never edited. A retake only inserts a new `Attempt`. `settle()` closing a timed-out attempt stays the only change to an old one.
- Correct answers, passages and quotes reach the browser only after the attempt is closed.
- Candidates keep today's rules: assignment link, one attempt unless the admin allows another.
- Reusable templates and per-component CSS in `shared/ui_kit/ui_kit/components/<name>/`, `.ui-<name>` with `__element` and `--modifier`, tokens `--ui-*`. DRY, SOLID, desktop only.
- Update `README.md` in the same commit as any change in behaviour, setup, commands or tests.
- Git: one straight line; branch from a freshly pulled `main`; commit messages `feat|fix|refactor|test|docs|chore: ...` ending with the session's attribution line. Never commit on `main`.
- Test command: `cd application && pytest <path> -q` (venv per README "Test").

## Review Focus
1. A staff member opens an admin address directly (`/interview/results`, `/audit`, `/settings`): refused with 403, not only hidden from the menu. (Task 4)
2. A candidate, or a staff account later changed back to candidate or disabled, uses the admin sign-in or a live session: refused on the next request, with the same message as a wrong password. (Task 4)
3. A staff member asks for another person's attempt, review or answer-save by ID: not found, nothing leaked. (Task 3, Task 7)
4. Review of an attempt still open (or timed out but not yet settled): no correct answer, passage or quote in the response or HTML. (Task 3, Task 7)
5. Download of a document that is hidden, deleted, or not linked to a domain the staff member can see: refused. (Task 7)

## File structure
- `application/migrations/versions/0016_attempt_question_source.py`, `0017_staff_learning.py`: new.
- `application/app/module.py`: add `ExamGateway`, its data classes, `Module.exams`, `Module.staff_navigation`.
- `application/app/modules/interview_management/gateway.py`: new, implements `ExamGateway`.
- `application/app/auth.py`: new, `StaffAdminAuthenticator`, `RoleChecker`.
- `application/app/modules/staff_learning/`: new module (`models.py`, `repository.py`, `permissions.py`, `domains/service.py`, `progress/service.py`, `materials/service.py`, `presenters/`, `web/`, `templates/`, `__init__.py`).
- `shared/ui_kit/ui_kit/components/progress_card/`: new component.
- `shared/service_kit/service_kit/web.py`: `pdf_response`, role-aware `app_page`; `auth/controller.py`: session flag.

---

### Task 1: Keep the source passage on attempt questions

**Files:**
- Create: `application/migrations/versions/0016_attempt_question_source.py`
- Modify: `application/app/modules/interview_management/models.py` (`AttemptQuestion`), `exams/marking.py` (`draw`)
- Test: `application/tests/interview_management/test_marking.py`, `test_attempts.py`, `tests/test_text_columns.py`

**Interfaces:**
- Produces: `AttemptQuestion.passage: str`, `.quote: str`, `.document_id: str | None`, `.document_name: str`, all defaulting to `""`/`None` for old rows. `draw()` dicts gain the same four keys copied from `Question`.

- [ ] **Step 1: Failing tests.** `test_draw_copies_the_source_of_each_question` (marking) asserts every dict from `draw()` has `passage`, `quote`, `document_id`, `document_name` equal to the question's. `test_a_started_attempt_stores_the_source` (attempts) asserts `AttemptQuestion` rows carry them. `test_old_attempt_questions_have_no_source` migrates to `0015`, inserts a row, upgrades to head, asserts `document_name == ""` and the row survives (pattern: `tests/resume_builder/test_migrations.py`).
- [ ] **Step 2:** Run the three tests; expect FAIL (missing keys/columns).
- [ ] **Step 3:** Add the four `Mapped[...]` TEXT columns (`document_id` nullable) with `default=""`. Migration adds them with `server_default=""` and a working `downgrade`. Extend `draw()`.
- [ ] **Step 4:** Run `pytest tests/interview_management tests/test_text_columns.py -q`; expect PASS (existing tests unchanged).
- [ ] **Step 5:** Commit `feat: keep each question's source on the attempt`.

### Task 2: Unlimited retakes for staff, same rules for candidates

**Files:** Modify `application/app/modules/interview_management/exams/attempts.py`; Test `tests/interview_management/test_attempts.py`

**Interfaces:**
- Produces: `AttemptService.start(self, participant: Participant, requirement_id: str, *, unlimited: bool = False) -> Attempt`. With `unlimited=True` the `no_attempt` rejection is skipped; everything else (open-attempt resume, `not_open`, numbering) is unchanged.

- [ ] **Step 1: Failing tests.** `test_start_refuses_a_second_attempt_by_default` (already true; asserts `Rejected("no_attempt")`), `test_unlimited_start_makes_attempt_two_and_three_and_leaves_one_unchanged`: after attempt 1 is submitted, `start(..., unlimited=True)` twice (finishing between) yields numbers 2 and 3, and attempt 1's `marks`, `rating_tenths`, `submitted_at`, `status` and its questions' `chosen` are equal to a snapshot taken before.
- [ ] **Step 2:** Run; expect FAIL on the unlimited test (TypeError).
- [ ] **Step 3:** Add the keyword-only parameter and the condition `if latest and not latest.retake_allowed and not unlimited`.
- [ ] **Step 4:** Run `pytest tests/interview_management/test_attempts.py tests/interview_management/test_portal.py -q`; PASS.
- [ ] **Step 5:** Commit `feat: let a start skip the admin-granted retake`.

### Task 3: The exam gateway

**Files:**
- Modify: `application/app/module.py`, `application/app/modules/interview_management/__init__.py` (set `Module.exams`), `shared/service_kit/service_kit/web.py`, `resume_builder/web/cvs.py` (use `pdf_response`)
- Create: `application/app/modules/interview_management/gateway.py`
- Test: `application/tests/interview_management/test_gateway.py`, `tests/resume_builder` CV download test (existing, must still pass)

**Interfaces (all in `app/module.py`, frozen dataclasses unless stated):**
- `RunningTest(requirement_id: str, title: str, question_count: int, minutes: int, pass_rating: int)`
- `AttemptView(id: str, requirement_id: str, title: str, number: int, status: str, marks: int | None, total: int, rating_tenths: int | None, passed: bool, started_at: datetime, submitted_at: datetime | None, seconds_left: int)`
- `QuestionView(id: str, position: int, text: str, options: list[str], marks: int, chosen: int | None)` (no answer key)
- `ReviewItem(text: str, options: list[str], correct: int, chosen: int | None, marks: int, passage: str, quote: str, document_name: str)`
- `StudyDocument(id: str, name: str, requirement_ids: tuple[str, ...])`
- `class ExamGateway(Protocol)`, every method async and keyed by `participant_id: str`:
  - `staff_authenticator() -> Authenticator`, an authenticator accepting enabled participants whose `kind == "staff"` only, checking `kind` and `enabled` on every `actor_for`.
  - `participant_id(session_id: str | None) -> str | None` for a staff session.
  - `running_tests() -> list[RunningTest]`; `assigned(participant_id) -> set[str]` (requirement IDs).
  - `start(participant_id, requirement_id) -> AttemptView` (calls `AttemptService.start(..., unlimited=True)`; `Rejected("not_open")` passes through).
  - `questions(participant_id, attempt_id) -> list[QuestionView] | None`; `save_answer(participant_id, attempt_id, question_id, option) -> bool`; `submit(participant_id, attempt_id, choices: dict[str, int]) -> AttemptView | None`.
  - `attempts(participant_id) -> list[AttemptView]` (settled, newest first); `attempt(participant_id, attempt_id) -> AttemptView | None`.
  - `review(participant_id, attempt_id) -> list[ReviewItem] | None`: `None` unless the attempt is the caller's **and** `status != "open"` after `settle()`.
  - `documents(requirement_ids: Iterable[str]) -> list[StudyDocument]`; `document_file(document_id) -> tuple[str, bytes] | None`.
  - `staff_members() -> list[tuple[str, str]]` (participant_id, name) of enabled staff, for the admin progress list.
- `Module.exams: ExamGateway | None = None`.
- `service_kit.web.pdf_response(filename: str, data: bytes) -> Response` (media type `application/pdf`, `content-disposition` attachment with a safe filename; lifted from `resume_builder/web/cvs.py::pdf`).

- [ ] **Step 1: Failing tests** (`test_gateway.py`, using the `world`/`run` fixtures and the `Exam` helper pattern in `test_attempts.py`): `test_running_tests_lists_only_open_tests_with_enough_questions`; `test_assigned_returns_only_the_participants_requirements`; `test_start_twice_after_submit_gives_numbers_1_2_and_keeps_1`; `test_questions_carry_no_answer_key` (fields of `QuestionView` have no `correct`); `test_another_participants_attempt_is_none_everywhere` (questions, save_answer False, submit None, attempt None, review None); `test_review_of_open_attempt_is_none`; `test_review_after_submit_has_correct_passage_and_document`; `test_review_of_old_attempt_has_empty_document_name`; `test_staff_authenticator_refuses_candidates_disabled_and_converted` (verify and actor_for both); `test_document_file_returns_name_and_bytes_and_none_when_deleted`.
- [ ] **Step 2:** Run `pytest tests/interview_management/test_gateway.py -q`; FAIL (import error).
- [ ] **Step 3:** Add the dataclasses/protocol and `pdf_response`; switch the CV download to it. Implement `InterviewGateway(services, files)` in `gateway.py` delegating to `AttemptService`, `SetupService.states()/available()`, `AssignmentService`, `LinkService`, `FileStore`, and `Repository`; `build()` sets `Module.exams=InterviewGateway(services, FileStore(settings.interview_files_path))`. Running = `SetupService.available(req)` non-None for each requirement in `RequirementDirectory.list()`.
- [ ] **Step 4:** Run `pytest tests/interview_management tests/resume_builder -q`; PASS.
- [ ] **Step 5:** Commit `feat: expose the exam flow to other modules through a gateway`.

### Task 4: Staff role, one sign-in, filtered menu

**Files:**
- Create: `application/app/auth.py`; Test `application/tests/test_staff_auth.py`
- Modify: `shared/service_kit/service_kit/permissions.py` (`Actor.staff: bool = False`), `auth/controller.py` (session gets `"staff": actor.staff`), `service_kit/app.py` (`Product.staff_navigation: tuple = ()`), `service_kit/web.py` (`app_page` uses `staff_navigation` when `request.session.get("staff")`), `application/app/main.py` (wire composite + checker), `application/app/product.py`, `application/app/dashboard.py`, `application/app/module.py` (`Module.staff_navigation: tuple[tuple[str, str, str], ...] = ()`), `application/app/installed.py` (no change yet)

**Interfaces:**
- Produces: `StaffAdminAuthenticator(admin: EnvAdminAuthenticator, staff: Authenticator)`: `verify` tries admin then staff, returning `Actor(name, session_id=stamp, staff=True)` for staff; `actor_for(session_id)` returns the admin actor if it equals the admin username else the staff actor; `known_name` as existing. `RoleChecker(staff_allowed: frozenset[str])`: admin actor → True; staff actor → `permission in staff_allowed`; else False. `product()` also builds `staff_navigation` from `Module.staff_navigation`.

- [ ] **Step 1: Failing tests** (`test_staff_auth.py`, using `create_app` and `TestClient` as in `tests/interview_management/test_portal.py`): `test_staff_signs_in_and_sees_only_staff_menu`; `test_staff_gets_403_on_interview_results_audit_and_settings` (GET each); `test_candidate_cannot_sign_in_and_message_matches_wrong_password`; `test_staff_changed_to_candidate_is_refused_on_next_request`; `test_disabled_staff_is_refused_on_next_request`; `test_admin_login_and_menu_unchanged`; `test_staff_root_redirects_to_staff_dashboard`.
- [ ] **Step 2:** Run; FAIL.
- [ ] **Step 3:** Implement as listed. `main.create_app` builds `StaffAdminAuthenticator` from the module that set `exams` (look up with a small `exam_gateway(installed)` helper next to `live_settings` in `installed.py`, `None` when absent: fall back to admin-only so existing tests keep working) and `RoleChecker(frozenset({"view_dashboard", Permission.USE_LEARNING}))` from `staff_learning.permissions`. Dashboard handler: `if request.session.get("staff"): return Redirect("/staff", status_code=303)`.
- [ ] **Step 4:** Run `pytest tests/test_staff_auth.py tests/test_web_app.py tests/test_application.py -q`; PASS.
- [ ] **Step 5:** Commit `feat: sign staff in to the admin app with their own menu`.

### Task 5: staff_learning tables and domain service

**Files:**
- Create: `application/migrations/versions/0017_staff_learning.py`; `modules/staff_learning/{__init__,models,repository,permissions}.py`, `domains/service.py`; Test `tests/staff_learning/{__init__,conftest,test_domains}.py`
- Modify: `application/app/modules/__init__.py` (export module)

**Interfaces:**
- Tables: `staff_domain(id, name unique, description, created_at, updated_at)`, `staff_domain_test(id, domain_id → staff_domain cascade, requirement_id, unique pair)`, `staff_document_visible(id, document_id unique, created_at)`; all TEXT.
- `Permission(StrEnum)`: `USE_LEARNING = "use_learning"` (staff and admin), `MANAGE_LEARNING = "manage_learning"` (admin only by the checker).
- `Domain(key: str, name: str, description: str, kind: str, requirement_ids: tuple[str, ...])`; `key` is `"req:<requirement_id>"` or `"sub:<id>"`.
- `DomainService(repository, requirements: RequirementDirectory, audit)`: `all() -> list[Domain]` (every requirement first, then subjects); `find(key) -> Domain | None`; `create(actor, data: dict[str, str]) -> Domain` (raises `AppError` VALIDATION for blank or duplicate name); `rename(actor, key, data)`; `delete(actor, key)` (subjects only; removes membership only); `set_tests(actor, key, requirement_ids: list[str])` (subjects only). Audit names `domain.create|update|delete|tests`.

- [ ] **Step 1: Failing tests:** `test_every_requirement_is_a_domain`; `test_create_rejects_blank_and_duplicate_names`; `test_subject_groups_requirements_and_a_requirement_can_be_in_many`; `test_delete_subject_keeps_tests_and_attempts` (attempt rows count unchanged); `test_requirement_domains_cannot_be_deleted_or_renamed`; `test_deleted_requirement_drops_out_of_a_subject`; migration test `test_0017_up_and_down`.
- [ ] **Step 2:** Run; FAIL.
- [ ] **Step 3:** Implement models, migration, repository (extends `service_kit.repository.Repository`), service.
- [ ] **Step 4:** Run `pytest tests/staff_learning tests/test_text_columns.py -q`; PASS.
- [ ] **Step 5:** Commit `feat: add domains for staff learning`.

### Task 6: Progress and materials services

**Files:** Create `modules/staff_learning/progress/service.py`, `materials/service.py`; Test `tests/staff_learning/test_progress.py`, `test_materials.py`

**Interfaces:**
- Consumes: `ExamGateway.attempts`, `.documents`, `DomainService.all`.
- `DomainProgress(domain: Domain, attempts: int, latest: AttemptView | None, best: AttemptView | None, trend: list[tuple[datetime, int]])` (only finished attempts count; trend is `(submitted_at, rating_tenths)` oldest first).
- `Summary(tests_taken: int, passed: int, average_tenths: int | None, best_tenths: int | None)`.
- `Growth(first_tenths: int | None, latest_tenths: int | None, change_tenths: int | None, monthly: list[tuple[str, int]])` (`monthly` is `("YYYY-MM", average tenths of finished attempts that month)`, oldest first; `change_tenths` is latest minus first finished attempt, `None` below two attempts).
- `ProgressService(gateway, domains)`: `growth(participant_id) -> Growth`; `organisation_monthly() -> list[tuple[str, int]]` (same monthly average over every staff member); `summary(participant_id) -> Summary`; `by_domain(participant_id) -> list[DomainProgress]` (domains with no attempt omitted; an attempt of a requirement counts in its requirement domain and in each subject containing it).
- `MaterialService(gateway, repository, domains, audit)`: `visible(domain_key) -> list[StudyDocument]` (only documents flagged visible); `set_visible(actor, document_ids: list[str])` (audit `material.visibility`); `download(participant_id_unused, document_id) -> tuple[str, bytes] | None`, `None` if the document is hidden, deleted, or not linked to any domain.

- [ ] **Step 1: Failing tests:** `test_summary_counts_finished_attempts_only`; `test_best_is_not_lowered_by_a_worse_retake`; `test_latest_and_trend_in_date_order`; `test_attempt_counts_in_requirement_and_subject_domains`; `test_domain_without_attempts_is_omitted`; `test_nothing_visible_until_flagged`; `test_download_refused_when_hidden_or_deleted_or_unlinked`; `test_average_rounds_half_up_in_tenths`; `test_growth_is_latest_minus_first_and_none_below_two_attempts`; `test_monthly_average_groups_by_month_and_ignores_open_attempts`; `test_organisation_monthly_covers_all_staff`. Use a fake `ExamGateway` in `tests/staff_learning/conftest.py` (also reused by Task 7 and 8 tests).
- [ ] **Step 2:** Run; FAIL.
- [ ] **Step 3:** Implement. Average = `(sum*2 + n) // (2n)` on tenths, same half-up rule as `marking.rating_tenths`.
- [ ] **Step 4:** Run `pytest tests/staff_learning -q`; PASS.
- [ ] **Step 5:** Commit `feat: compute staff progress and serve study materials`.

### Task 7: Staff pages

**Files:**
- Create: `modules/staff_learning/web/staff.py`, `presenters/{dashboard,tests,review,materials}.py`, `templates/staff_{dashboard,tests,take,result,results,materials}.html`, `shared/ui_kit/ui_kit/components/progress_card/{progress_card.html,progress_card.css}`; Test `tests/staff_learning/test_staff_web.py`
- Modify: `shared/ui_kit/ui_kit/__init__.py` (export `ProgressCard`), `modules/staff_learning/__init__.py` (`build`), `application/app/installed.py` (register), module `staff_navigation`

**Interfaces:**
- Routes (all `require(Permission.USE_LEARNING, "learning")`, identity from `gateway.participant_id(session)`; unknown identity raises `LoginRequired`): `GET /staff` dashboard; `GET /staff/tests`; `POST /staff/tests/{requirement_id}/start` → redirect `/staff/attempts/{id}`; `GET /staff/attempts/{id}` (open: quiz page via the existing `quiz_question` component and `Countdown`; closed: redirect to result); `POST /staff/attempts/{id}/answer`; `POST /staff/attempts/{id}/submit`; `GET /staff/attempts/{id}/result` (tiles, then review through the existing `answer_review`/`question_review` components, only when closed); `GET /staff/results`; `GET /staff/materials`, `GET /staff/materials/{document_id}` (download via `pdf_response`).
- `ProgressCard(title, attempts, latest, best, trend: list[int], href)` dataclass in ui_kit.
- Staff navigation: Dashboard `/staff`, Tests `/staff/tests`, My results `/staff/results`, Study materials `/staff/materials` (group `Learning`).

- [ ] **Step 1: Failing tests** (`TestClient`, fake gateway or real app per Task 4 fixtures): dashboard shows tiles and one card per attempted domain and none for others; tests page lists assigned first with a badge and shows attempts and best; start twice after submit creates numbers 1 and 2 and `/staff/results` lists both; **review focus 3**: another person's attempt id on answer, submit, result → 404; **review focus 4**: result of an open attempt returns 303 to the quiz and its HTML (and the quiz page) contain none of the correct option text, passage or quote (use sentinel strings); closed attempt result contains correct answer, passage and document name, and "source not recorded" when `document_name` is empty; **review focus 5**: download of hidden, deleted, unlinked document → 404, visible → 200 `application/pdf`; a start on a closed test shows the "not open" message.
- [ ] **Step 2:** Run; FAIL.
- [ ] **Step 3:** Implement handlers (thin: call services, build presenter output, `app_page`), presenters as pure functions, templates extending `layout/layout.html` and reusing `page_header`, `card`, `table`, `tile`, `empty_state`. Progress card is the only new component; trend is a small inline SVG polyline built in the presenter from ratings.
- [ ] **Step 4:** Run `pytest tests/staff_learning tests/test_staff_auth.py -q` and `cd shared/ui_kit && pytest -q`; PASS.
- [ ] **Step 5:** Commit `feat: add the staff dashboard, tests, review and study materials`.

### Task 8: Admin pages for domains, materials and staff progress

**Files:** Create `modules/staff_learning/web/admin.py`, `presenters/admin.py`, `templates/learning_{domains,domain,materials,staff}.html`; Test `tests/staff_learning/test_admin_web.py`

**Interfaces:** Routes guarded by `require(Permission.MANAGE_LEARNING, "learning")`: `GET/POST /learning/domains`, `GET /learning/domains/{key}`, `POST /learning/domains/{key}` (rename), `POST /learning/domains/{key}/delete`, `POST /learning/domains/{key}/tests`; `GET/POST /learning/materials` (tick documents visible); `GET /learning/staff` (read-only table of staff with tests taken, passed, average, best and growth; `GET /learning/staff/{participant_id}` shows that person's summary, a progress card per domain, a growth trend, every attempt, and a reserved "Courses" section that reads "Courses appear here once the Academic module is added", with no data source behind it; uses `ProgressService` per participant, listing members with `ExamGateway.staff_members()` from Task 3). Navigation group `Staff Learning`: Domains, Study materials, Staff progress. Participant delete confirmation text gains the warning "Their attempts and progress are deleted too" (`interview_participant_panel.html`).

- [ ] **Step 1: Failing tests:** `test_staff_detail_shows_growth_domains_attempts_and_empty_courses_section`; `test_unknown_or_non_staff_participant_detail_is_404`; admin creates, renames, deletes a subject, attaches tests; staff gets 403 on each route (**review focus 1**); admin marks a document visible and staff then sees it; staff list shows each member's numbers; participant delete confirmation shows the warning; admin changes a participant's kind candidate → staff and staff can then sign in, staff → candidate and the live session is refused (review focus 2).
- [ ] **Step 2:** Run; FAIL.
- [ ] **Step 3:** Implement with the existing `page_header`, `table`, `pick_list`, `modal` components; no new CSS component.
- [ ] **Step 4:** Run `pytest tests/staff_learning tests/interview_management -q`; PASS.
- [ ] **Step 5:** Commit `feat: add the admin pages for domains and staff progress`.

### Task 9: Wire-up, end-to-end, docs

**Files:** Modify `application/app/installed.py` (add `modules.staff_learning.build(settings, resources, exams=interview.exams, requirements=resume.requirements)` after interview_management; capture its return), `application/app/module.py` (audit names), `application/app/dashboard.py` untouched, `docs/staff_learning/design.md` (record the gateway change), `README.md` (new "Staff Learning" section: sign-in, roles, domains, materials, retakes, convert candidate to staff, upgrade note about migrations 0016-0017; add to Layout table), `docs/architecture.md` (module list); Test `tests/staff_learning/test_end_to_end.py`, `tests/test_startup.py`

**Interfaces:** The module `build(settings, resources, *, exams: ExamGateway, requirements: RequirementDirectory) -> Module` with `staff_navigation` set, `navigation` for admin pages, `audit_actions` for `domain.*` and `material.visibility`, a `dashboard` section (Staff members, Staff tests taken, Staff passed, Average rating this month, and a small organisation-wide monthly average trend from `ProgressService.organisation_monthly`).

- [ ] **Step 1: Failing test:** `test_staff_journey`: admin creates a candidate participant, converts to staff, opens a test with approved questions, assigns it; staff signs in, sees dashboard empty, starts, answers, submits, sees review with passage, retakes twice, sees three attempts with attempt 1 byte-identical in the database, domain card shows best and latest, downloads a visible document; then admin sees the same attempts on Staff progress. Extend `test_startup.py` to assert the module's tables migrate with `alembic upgrade head`.
- [ ] **Step 2:** Run; FAIL until wired.
- [ ] **Step 3:** Wire and write docs. In the README, state the staff sign-in uses the same username and password the Admin gave on the Participants page.
- [ ] **Step 4:** Run the whole suite: `(cd shared/ui_kit && pytest) && (cd shared/ai_kit && pytest) && (cd application && pytest)`; PASS. Start with `docker compose up --build`, sign in as the env admin and as a staff participant, and walk the journey by hand; report what was and was not checked.
- [ ] **Step 5:** Commit `feat: wire the staff learning module and document it`.

---

## Self-review
- Admin monitoring: staff list and detail with growth (T6, T8), organisation growth on the dashboard (T9). Courses taken and learning completed are NOT planned: Academic has no design, so only an empty reserved section exists (T8). Plan it when Academic is designed.
- Spec coverage: sign-in and roles (T4), domains (T5), dashboard and progress (T6, T7), running tests, retakes, review, materials (T3, T7), admin pages and visibility (T8), passage migration (T1), convert candidate to staff and delete warning (T8), reuse and no-import rule (T3), README/docs (T9). The design's `exam_kit` is replaced by the gateway and recorded in T9.
- Types: `AttemptView`, `ReviewItem`, `StudyDocument`, `ExamGateway` names are used identically in T3, T6, T7, T8. `ExamGateway.staff_members` is defined in T3 and only consumed in T8.
- Retakes never edit old attempts: asserted in T2, T3 and T9.
