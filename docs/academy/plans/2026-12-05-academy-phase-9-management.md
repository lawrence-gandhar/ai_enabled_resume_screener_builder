# Academy phase 9: Academy Management

> **Note (after the phase 9 review):** the category rename, the Delete card and the course list were revised and now follow the shared components (see the Phase 10 design in `docs/academy/design.md`). The plan body below is the original and is not rewritten.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Admin sidebar gets an **Academy Management** dropdown with **Analytics**, **Category Management** and **Course Management**: manage the two-level category tree, audit courses with filters and delete them, and read course analytics.

**Architecture:** The product wiring learns Admin dropdowns (the shared sidebar already renders them). A `CategoryAdminService` owns category changes behind rules (unique sibling names, two levels, no first child under a parent that has courses). `academy_course_status` gains an `awaiting_review` flag (migration 0025) so "waiting for review" is data. An `AnalyticsService` answers with aggregate queries in the repository. The flat Admin Courses page becomes Course Management (filters), and the Admin course page gains Delete. Breakdowns use a new ui_kit `bar_list` component.

**Tech Stack:** Litestar, SQLAlchemy, hand-written Alembic migration, Jinja, ui_kit macros, pytest.

**Spec:** [docs/academy/design.md](../design.md), section "Revision 2026-12-04", part "Phase 9: Academy Management in detail" (and Admin Panel: Academy Management, Categories, Statuses are data); phase 9 of "Phases".

## Global Constraints
- Branch `feature/academy-admin-panel` (cut from up-to-date `main`); linear history; ONE commit for the phase (implementers commit per task, the controller squashes); Sonnet-only subagents; README updated.
- TEXT columns for strings; IDs from `new_id`; no foreign key to other modules; modules never import each other.
- Code never names a status: "waiting for review" is the `awaiting_review` flag; catalog is `in_catalog`. Seeded keys appear only in `statuses/seed.py` and migration 0025.
- Every Academy Management page and POST is guarded by `Permission.MANAGE_ACADEMY`; every POST form carries the hidden `_csrf_token`; escape all output (category names are user text).
- Categories are never deleted. Two levels only. Names trimmed, non-blank, unique among siblings (case-insensitive). Refusals use `Rejected(code)` with messages in `academy/errors.py`; a refused POST re-renders the page with the message and HTTP 200 and changes nothing.
- Audit every category change and course delete with the actor's label (`self._audit.record(who, action, subject, "success", {...})`); register labels in the Academy module's `audit_actions`.
- Baseline: run the suites before starting; keep the counts as the floor. Existing tests change only where this plan says (the Admin menu test, the admin list tests, the `admin` fixture's status rows).

## Review Focus
- Adding a child under a parent that already has courses is refused; adding one under an empty parent works and makes the parent unselectable for new courses.
- Same name under the same parent in other letter case is refused; the same name under a different parent is allowed.
- A hand-made POST to rename, move or toggle a category that does not exist is a 404, not a crash; a child cannot be given children.
- Admin delete of a course with learners is refused with nothing removed; without learners it removes lessons, reviewers, events and ratings.
- Filters combine; an unknown status or category id in the query string shows an empty list, not an error; a `<script>` in a category name or title shows as text.
- Analytics on an empty installation shows zeros and "No reviews yet", not an error; a course still waiting is left out of the average; a withdrawal by the author is not a review.
- A non-Admin (staff) gets 403 on every new page and POST.

---

### Task 1: Admin dropdown menu

**Files:**
- Modify: `application/app/module.py` (Module), `application/app/product.py`, `shared/service_kit/service_kit/web.py` (`app_page`), `shared/service_kit/service_kit/app.py` (Product, if it holds `staff_menus`), `application/app/modules/academy/__init__.py`, `presenters/admin.py`
- Test: `application/tests/academy/test_menu.py`, a service_kit test for `app_page` menus if one exists

**Interfaces:**
- Produces: `Module.menu_name: str = ""` and `Module.menu_icon: str = ""`: when `menu_icon` is set, the Admin items of the module form a dropdown titled `menu_name or name`. `Product` gains `menus: dict[str, str]` (group title → icon) used by `app_page` for the Admin (non-staff) nav exactly as `staff_menus` is for staff; the group in each nav tuple is `module.menu_name or module.name` when `menu_icon` is set.
- Academy `navigation` becomes `(("Analytics", f"{BASE}/analytics", "la-chart-bar"), ("Category Management", f"{BASE}/categories", "la-sitemap"), ("Course Management", ADMIN_PATH, "la-tasks"))` with `BASE = "/academy/admin"`; `menu_name="Academy Management"`, `menu_icon="la-graduation-cap"`.

- [ ] **Step 1: Write the failing tests** in `test_menu.py`: the Admin menu shows a dropdown titled "Academy Management" containing Analytics, Category Management, Course Management in that order, and no "Courses" item; on `/academy/admin/courses` the dropdown is open (`<details ... open>`); the staff menu is unchanged; other modules' Admin items stay flat. Update the old Admin-menu test that expects "Courses".
- [ ] **Step 2: Run** `pytest application/tests/academy/test_menu.py` — expect FAIL.
- [ ] **Step 3: Implement** the fields and wiring above; the two new addresses may 404 until Tasks 3 and 7, so the dropdown test uses only pages that exist or checks hrefs in the HTML.
- [ ] **Step 4: Run** the menu tests and `pytest shared/service_kit` — expect PASS.
- [ ] **Step 5: Commit** `feat: add the Academy Management dropdown to the Admin menu`.

### Task 2: Category management service

**Files:**
- Create: `application/app/modules/academy/categories/admin.py`
- Modify: `repository.py`, `errors.py`, `services.py`, `__init__.py` (build and `audit_actions`: `category.create` "Added course category", `category.rename` "Renamed course category", `category.move` "Moved course category", `category.activate` "Activated course category", `category.deactivate` "Deactivated course category")
- Test: `application/tests/academy/test_category_admin.py`

**Interfaces:**
- Produces `CategoryAdminService(repository, audit)` with: `tree() -> list[CategoryNode]` where `CategoryNode(category: Category, depth: int, courses: int, parent_active: bool, can_move_up: bool, can_move_down: bool)` in `Repository.categories()` order; `add(who, name, parent_id="") -> Category`; `rename(who, category_id, name) -> Category | None`; `move(who, category_id, direction: str) -> bool` (`"up"`/`"down"`, swaps `sort` with the neighbouring sibling, renumbering siblings 10, 20, ... first so equal sorts cannot stick); `set_active(who, category_id, active: bool) -> Category | None`. `None`/`False` means unknown id. Reuse the existing `Rejected` codes style; new codes `bad_name`, `duplicate_name`, `bad_parent`, `parent_has_courses` with messages: "Enter a category name.", "A category with this name already exists here.", "Choose a top-level category as the parent.", "This category already has courses, so it cannot be split into sub-categories."
- Produces `Repository.category_course_counts() -> dict[str, int]` (course count per `category_id`, one grouped query).
- Wire `Services.category_admin`.

- [ ] **Step 1: Write the failing tests** (service level, using the existing academy conftest fixtures): add parent; add child; add child under a child → `bad_parent`; add child under unknown parent → `bad_parent`; add child under a parent that has a course → `parent_has_courses`; blank or whitespace name → `bad_name`; `"Tech"` then `"tech"` under the same parent → `duplicate_name`, same name under another parent works; rename to a sibling's name refused, rename to its own name in new case allowed; `move` swaps order of two siblings, first-up and last-down are no-ops returning True; `set_active(False)` on a parent leaves `CategoryService.choices()` without its children, `set_active(True)` brings them back; unknown ids return None/False; each change writes one audit record.
- [ ] **Step 2: Run** `pytest application/tests/academy/test_category_admin.py` — expect FAIL.
- [ ] **Step 3: Implement** the service and the repository query.
- [ ] **Step 4: Run** the new tests plus `tests/academy/test_categories.py` — expect PASS.
- [ ] **Step 5: Commit** `feat: add Academy category management rules`.

### Task 3: Category Management pages

**Files:**
- Create: `application/app/modules/academy/web/categories.py`, `presenters/categories.py`, `templates/academy_admin_categories.html`
- Modify: `__init__.py` (register `PAGES`)
- Test: `application/tests/academy/test_category_admin_web.py`

**Interfaces:**
- Consumes: Task 2's `CategoryAdminService`, `services(request).category_admin`.
- Produces `CategoryController` at `/academy/admin/categories` (guard `MANAGE_ACADEMY`): `GET` the tree page; `POST /` add (`name`, optional `parent_id`); `POST /{id}/rename` (`name`); `POST /{id}/move` (`direction`); `POST /{id}/active` (`active` = `"1"`/`"0"`). Success redirects 303 to the page with `?notice=`; a `Rejected` re-renders with the message, HTTP 200; an unknown id is 404 via `not_found("category")`.
- Page layout: a card "Add category" (name + parent select listing top-level categories, first option "Top level"), then a card "Categories" table: indented name, state badge (Active / Inactive, and "Inactive (parent)" when the parent is inactive), course count, row actions (rename inline form, up/down, activate/deactivate) as small `post_button`/forms from existing ui_kit macros.

- [ ] **Step 1: Write the failing tests** through the real app (`admin`, `web` fixtures): page lists categories with counts; add parent then child shows the nesting; refused duplicate shows its message and adds nothing; rename, move and toggle redirect with notices and change order/state; unknown id → 404; staff session → 403 on GET and each POST; a `<script>` name renders escaped.
- [ ] **Step 2: Run** `pytest application/tests/academy/test_category_admin_web.py` — expect FAIL.
- [ ] **Step 3: Implement** controller, presenter and template with ui_kit macros only (no inline styles; new CSS, if any, in the component's own folder).
- [ ] **Step 4: Run** the new tests and the menu tests — expect PASS.
- [ ] **Step 5: Commit** `feat: add the Category Management page`.

### Task 4: The awaiting_review status flag

**Files:**
- Modify: `models.py` (`CourseStatus.awaiting_review: bool`, default False), `statuses/seed.py` (add an eighth tuple element), `application/tests/academy/conftest.py`, `application/tests/test_staff_auth.py` (the `admin` fixture), any other place that inserts statuses from `SEED_STATUSES`
- Create: `application/migrations/versions/0025_academy_awaiting_review.py`
- Test: `application/tests/test_startup.py`, `application/tests/academy/test_statuses.py`

**Interfaces:**
- `SEED_STATUSES` rows become `(key, label, tone, sort, in_catalog, author_can_edit, is_initial, awaiting_review)`; `submitted` and `in_review` are True, the rest False.
- Migration 0025 (`revision="0025"`, `down_revision="0024"`, `batch_alter_table`, `server_default` false) adds the column and sets it true for keys `submitted` and `in_review`; downgrade drops it. No app imports.
- `StatusService.awaiting_ids() -> set[str]`: IDs of statuses with the flag.

- [ ] **Step 1: Write the failing tests:** upgrade from `0024` with a course in Submitted keeps it and flags the two statuses; downgrade works; `awaiting_ids()` returns exactly the two seeded ones.
- [ ] **Step 2: Run** `pytest application/tests/test_startup.py application/tests/academy/test_statuses.py -k "awaiting"` — expect FAIL.
- [ ] **Step 3: Implement** model, seed, migration, service method, fixture updates.
- [ ] **Step 4: Run** the whole `tests/academy` folder, `test_startup.py` and `test_staff_auth.py` — expect PASS.
- [ ] **Step 5: Commit** `feat: flag the statuses that wait for review`.

### Task 5: Course Management list, filters and Admin delete

**Files:**
- Modify: `admin/service.py`, `repository.py`, `web/admin.py`, `presenters/admin.py`, `errors.py` (reuse `has_learners`; message tells the Admin to unpublish instead), `templates/academy_admin_courses.html`, `templates/academy_admin_course.html`, `__init__.py` (`audit_actions` already has `course.delete`)
- Test: `application/tests/academy/test_admin.py`, `test_admin_web.py`

**Interfaces:**
- `AdminService.courses(filters: CourseFilters = CourseFilters()) -> list[AdminCourse]` where `CourseFilters(text: str = "", status_id: str = "", category_id: str = "", author_id: str = "", waiting: bool = False)`; `AdminCourse` gains `category: str` (label via `CategoryService.labels()`) and `window: str` ("Open", "Not started", "Ended", or "Not in catalog" computed from the status flag and dates with the same injectable `today`). `text` matches the title case-insensitively; `waiting` keeps courses whose status is in `StatusService.awaiting_ids()`; filters combine with AND; unknown ids give an empty list.
- `AdminService.delete(who, course_id) -> bool` (False for unknown): refuses with `Rejected("has_learners")` when `Repository.has_learners`; otherwise `Repository.delete_course` and an audit record `course.delete` with the course title.
- Routes: `GET /academy/admin/courses?q=&status=&category=&author=&waiting=1`; `POST /academy/admin/courses/{id}/delete` → 303 to the list with notice "Course deleted."; a refusal re-renders the course page with the message.
- List page: a filter form (GET) above the table with the five filters, status/category/author as selects (statuses from `StatusService.all()`, categories from `CategoryService.choices()` plus inactive ones via `labels()`, authors from staff members), a "Waiting for review" checkbox and a Clear link; the page title becomes "Course Management". Course page: a Danger card "Delete course" with a confirm `post_button`.

- [ ] **Step 1: Write the failing tests:** service-level filters (each alone, two combined, unknown ids, case-insensitive title, waiting uses the flag); `window` values at the edge days; delete refused with learners and nothing removed; delete removes lessons, reviewers, events, ratings and writes one audit record; web: list shows the new columns and filter form, filtered URLs narrow the list, delete button present, POST delete redirects and the course is gone, staff → 403, `<script>` title escaped.
- [ ] **Step 2: Run** `pytest application/tests/academy/test_admin.py application/tests/academy/test_admin_web.py` — expect FAIL.
- [ ] **Step 3: Implement.** Filter in the repository or service with one query for courses, reusing the existing batched lookups (lessons, learners, ratings).
- [ ] **Step 4: Run** the academy folder — expect PASS.
- [ ] **Step 5: Commit** `feat: add Course Management filters and Admin delete`.

### Task 6: Analytics service

**Files:**
- Create: `application/app/modules/academy/admin/analytics.py`
- Modify: `repository.py`, `services.py`, `__init__.py`
- Test: `application/tests/academy/test_analytics.py`

**Interfaces:**
- Produces `AnalyticsService(repository, statuses, categories, today: Callable[[], date] = utc_today)` with `report() -> Analytics`:
  `Analytics(courses: int, in_catalog: int, waiting: int, learners: int, completions: int, average_review: timedelta | None, by_status: list[Count], by_category: list[Count], weekly: list[Count], top: list[TopCourse])`; `Count(label: str, value: int)`; `TopCourse(id: str, title: str, learners: int, completions: int)`.
  - `by_status`: one entry per active status in sort order, zeros included; `by_category`: per category label with courses, descending by value then label; `weekly`: the last 8 Monday-start UTC weeks ending with the current week, oldest first, label `"%d %b"` of the Monday, zeros included, counted from `Course.created_at`; `top`: up to 5 by learners (unenrolled excluded) then title, with completions computed by the existing `label(...) == "Completed"` rule.
  - `average_review`: per the design (enter an awaiting status → next event leaving to a non-awaiting status, ignoring events whose `actor_id` is the course's `owner_id`; courses still waiting excluded; `None` when no pair).
- Repository aggregates: `course_counts_by_status()`, `course_counts_by_category()`, `course_created_dates() -> list[datetime]`, `all_events() -> list[ReviewEvent]` ordered by course then time; no per-course query loops.

- [ ] **Step 1: Write the failing tests:** empty installation (all zeros, eight zero weeks, `average_review is None`, `top == []`); counts by status and category; a course created this week and one nine weeks ago land in the right bucket (inject `today`); in_catalog and waiting use flags; average review = mean of two reviewed courses (one 2h, one 4h → 3h); a withdrawal by the author is not a review; a course still In review is excluded; top order and the five-row cap, completions counted.
- [ ] **Step 2: Run** `pytest application/tests/academy/test_analytics.py` — expect FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the new tests and the academy folder — expect PASS.
- [ ] **Step 5: Commit** `feat: add Academy analytics`.

### Task 7: Analytics page and the bar_list component

**Files:**
- Create: `shared/ui_kit/ui_kit/components/bar_list/bar_list.html`, `bar_list.css` (follow how `timeline` registers its macro and CSS), `application/app/modules/academy/web/analytics.py`, `presenters/analytics.py`, `templates/academy_admin_analytics.html`
- Modify: `__init__.py` (register `PAGES`), `shared/ui_kit/tests/test_components.py`
- Test: `application/tests/academy/test_analytics_web.py`

**Interfaces:**
- Produces macro `bar_list(rows, empty)` where each row is `{label, value, hint?}`; bar width is `value / max(values)` as a percentage in a CSS custom property (`--ui-bar`), colours from `tokens.css`; an `aria`-readable text value beside each bar; the empty text shows when there are no rows or all values are zero.
- `GET /academy/admin/analytics` (guard `MANAGE_ACADEMY`): `Tile` row (reuse `Tile`) for Courses, In the catalog, Waiting for review, Learners, Completions, Average review time (`"No reviews yet"` or e.g. `"3 h 20 min"` / `"2 d 4 h"` formatted by a presenter function), then cards "Courses by status", "Courses by category", "New courses per week", and a "Most popular courses" table linking each title to its Admin course page.

- [ ] **Step 1: Write the failing tests:** ui_kit render test for `bar_list` (widths 100% for the max and proportional others, zero-only shows the empty text, labels escaped); web test seeds courses and asserts tiles, status rows, weekly rows, top link; empty installation page renders "No reviews yet" and the empty texts; staff → 403; `<script>` in a category name escaped.
- [ ] **Step 2: Run** `pytest shared/ui_kit/tests/test_components.py application/tests/academy/test_analytics_web.py` — expect FAIL.
- [ ] **Step 3: Implement** component, presenter, controller, template.
- [ ] **Step 4: Run** both test files and the whole academy folder — expect PASS.
- [ ] **Step 5: Commit** `feat: add the Analytics page`.

### Task 8: Docs, README and data flow

**Files:**
- Modify: `README.md`, `docs/academy/design.md` (an "As built" bullet under Phase 9 listing the audit labels, error messages and any rulings), `system_designs/academy/data_flow.drawio` (add the page "Academy - Management": admin menu → category admin, course management, analytics; status flag; delete cascade)
- Test: `application/tests/test_startup.py` (README mentions nothing testable; skip) — run the full suites.

- [ ] **Step 1: Update README** (Academy section: the dropdown, category rules, filters, delete rule, analytics, migration 0025 and the advice to back up the database before `docker compose up -d --build`).
- [ ] **Step 2: Update the design "As built" bullet and the drawio** (new diagram page; leave the `.bkp` file alone).
- [ ] **Step 3: Run** the full application and shared test suites — expect the baseline counts plus the new tests, all PASS.
- [ ] **Step 4: Commit** `docs: describe Academy Management`.

## Rulings
- Admin dropdown needs a small product change (`Module.menu_name`/`menu_icon`, `Product.menus`); the existing staff dropdown is not touched.
- Categories are never deleted; re-parenting is not offered (avoids orphaned course labels).
- The dashboard tile "Published courses" keeps its meaning (status has `in_catalog`).
- Analytics weeks use UTC with Monday as the first day.
