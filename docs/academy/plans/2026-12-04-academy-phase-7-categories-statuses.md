# Academy phase 7: categories and statuses

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Courses get a category and a database-driven status (replacing the `draft`/`published` text), staff see the status of every course they created, the menu items are renamed Create Course and Course Catalog, and the sidebar scrolls with a thin custom scrollbar.

**Architecture:** Two new tables (`academy_category`, `academy_course_status`) and two changed columns on `academy_course` (`category_id`, `status_id` replacing `status`), one hand-written migration (0023) that seeds the statuses and one category and maps existing courses. A `CategoryService` and a `StatusService` own the rules; every place that compared `status == "published"` now reads the status row's `in_catalog` flag. Authors still publish directly in this phase (approval comes in phase 8); the status moves they make here are interim and use the seeded keys.

**Tech Stack:** Litestar, SQLAlchemy, hand-written Alembic migration, Jinja, ui_kit macros (`badge`), pytest.

**Spec:** [docs/academy/design.md](../design.md), section "Revision 2026-12-04", parts Renames, Categories, Statuses are data, Sidebar; phase 7 of "Phases".

## Global Constraints
- Branch `feature/academy-management` (cut from up-to-date `main`); linear history; the owner wants the phase in ONE commit (implementers commit per task, the controller squashes); Sonnet-only subagents; README updated.
- TEXT columns for strings (Boolean and Integer only for flags and sort); IDs from `new_id`; no foreign key to other modules.
- Code reads status **flags** (`in_catalog`, `author_can_edit`, `is_initial`, `active`), never a status name. The only exception is the interim author and Admin moves in `CourseService` / `AdminService`, which look up the seeded keys `draft`, `approved`, `unpublished` through `StatusService.by_key`; phase 8 replaces them with transition rows.
- Status `tone` is one of the existing `badge` tones (`neutral`, `success`, `warning`, `danger`); no new component is needed. (The design says "colour"; this plan calls it `tone`, and Task 6 corrects the design.)
- Seeded statuses (key, label, tone, sort, in_catalog, author_can_edit, is_initial): `draft` Draft neutral 10 F T T; `submitted` Submitted warning 20 F F F; `in_review` In review warning 30 F F F; `changes_requested` Changes requested danger 40 F T F; `on_hold` On hold neutral 50 F F F; `approved` Approved success 60 T T F; `unpublished` Unpublished neutral 70 F T F. All `active` true.
- Migration maps `draft`→`draft`, `published`→`approved`, and any `locked` course → `unpublished` (keeping `locked` true; the column is retired in phase 9). Existing courses get the seeded category "General". Seeding is system configuration, not demo data, so it does not conflict with the empty seeder.
- Categories: two levels. A course may take a child, or a parent that has no children. Deactivating a parent also blocks its children for new courses. Existing courses keep a deactivated category and stay visible; updating a course whose category is deactivated is allowed as long as the category is unchanged.
- Escape all output; every POST form carries the hidden `_csrf_token`. Modules never import each other.
- Baseline: run the suites before starting and keep the counts as the floor (ui_kit, ai_kit, application). Existing tests change only where this plan says so.

## Review Focus
- A course migrated from `published` is still in the Course Catalog and enrollable; from `draft` it is not; from a `locked` one it is not and the author still cannot republish it.
- Creating a course in a deactivated category, or in a parent that has children, is refused with a message; nothing is stored.
- Editing a course whose category was deactivated later still saves.
- A parent deactivated after a child is active blocks the child.
- Course Catalog, resource download rules (attached to a catalog-visible course), enrolment and the Admin overview all agree on what "published" means: the `in_catalog` flag.
- An unknown `category_id` or a category id sent by hand for an inactive category gets the same refusal as the form, not a 500.
- The sidebar still pins its brand while a long menu scrolls, and the scrollbar is thin in Firefox and WebKit.

## Rulings
- Category is required on Create Course (the migration's "General" guarantees at least one exists before Category Management arrives in phase 9).
- Staff pick the category on Create Course and can change it on the edit page.
- "My courses" shows each course's status as a `badge` with the status label and tone. The latest feedback column comes with phase 8, which creates feedback.
- A course whose status row is missing is a data error: `StatusService` raises `LookupError`; nothing falls back to a name.

---

### Task 1: Scrolling sidebar

**Files:**
- Modify: `shared/ui_kit/ui_kit/components/sidebar/sidebar.css`, `shared/ui_kit/ui_kit/tokens/tokens.css` (two scrollbar tokens)
- Test: `shared/ui_kit/tests/test_components.py`

**Interfaces:** Produces CSS only. Tokens `--ui-scroll-thumb` and `--ui-scroll-thumb-hover`.

- [ ] **Step 1: Write the failing test** `test_sidebar_scrolls_between_pinned_brand_with_a_thin_scrollbar` reading `sidebar.css` and `tokens.css` as text: asserts `overflow-y: auto` and `min-height: 0` on the scrolling area, `scrollbar-width: thin`, `scrollbar-color`, `::-webkit-scrollbar` with `width: 4px`, and that no hex colour appears inside the scrollbar rules (they use `var(--ui-scroll-thumb`).
- [ ] **Step 2: Run** `pytest shared/ui_kit/tests/test_components.py -k sidebar_scrolls` — expect FAIL.
- [ ] **Step 3: Implement.** In `sidebar.html` wrap the item loop in `<div class="ui-sidebar__scroll">` (the brand stays outside it, above). In `sidebar.css` make `.ui-sidebar` keep `height: 100vh` and let `.ui-sidebar__scroll { flex: 1 1 auto; min-height: 0; overflow-y: auto; padding-bottom: 1rem; scrollbar-width: thin; scrollbar-color: var(--ui-scroll-thumb) transparent; }` with a 4px WebKit track and thumb (rounded, hover colour). Add the two tokens to `tokens.css` as translucent light colours that suit `--ui-rail`.
- [ ] **Step 4: Run** the whole ui_kit suite — expect PASS, count at or above baseline. Check the existing sidebar tests still pass (they assert on structure; the wrapper must not break `ui-sidebar__group` counts).
- [ ] **Step 5: Commit** `feat: scroll the sidebar with a thin scrollbar`.

### Task 2: Renames

**Files:**
- Modify: `application/app/modules/academy/web/staff.py` (titles `Course Catalog`, `Create Course`), `application/app/modules/academy/web/courses.py` (docstring), `application/app/modules/academy/templates/academy_courses.html` (page card title stays "My courses"), `docs/academy/design.md` (old phase-text mentions), tests that assert the old labels (`tests/academy/test_menu.py`, `test_courses_web.py` and any hit of `grep -rn "Created Courses\|\"Catalog\"" application/tests`)
- Test: `application/tests/academy/test_menu.py`

**Interfaces:** `staff.CATALOG.title == "Course Catalog"`, `staff.CREATED.title == "Create Course"`; `MENU` follows. Addresses unchanged.

- [ ] **Step 1: Update the menu test first** to expect the labels `My Learning`, `Course Catalog`, `Create Course`, `Resources` in that order; add `test_old_menu_labels_are_gone` asserting neither "Created Courses" nor "Catalog" alone appears in the rendered staff menu.
- [ ] **Step 2: Run** `pytest application/tests/academy/test_menu.py` — expect FAIL.
- [ ] **Step 3: Implement** the two title changes and fix the other mentions found by the grep.
- [ ] **Step 4: Run** `pytest application/tests/academy` — expect PASS.
- [ ] **Step 5: Commit** `feat: rename Created Courses and Catalog`.

### Task 3: Tables, migration and seed

**Files:**
- Modify: `application/app/modules/academy/models.py`, `application/tests/academy/conftest.py`, `application/tests/test_startup.py`
- Create: `application/migrations/versions/0023_academy_categories_statuses.py`
- Test: `application/tests/test_startup.py`

**Interfaces:**
- Produces models: `Category(id, parent_id: str = "" for top level, name: str, active: bool = True, sort: int = 0)`, table `academy_category`; `CourseStatus(id, key: str unique, label, tone, sort: int, in_catalog: bool, author_can_edit: bool, is_initial: bool, active: bool)`, table `academy_course_status`. `Course` loses `status`, gains `category_id: str = ""` and `status_id: str` (no default; required).
- Produces `SEED_STATUSES` (a tuple of the seven rows from Global Constraints) in a new `application/app/modules/academy/statuses/seed.py`, imported by both the migration-independent test conftest and the service tests. The migration holds its own copy of the rows (migrations never import app code), and a test asserts the two stay equal.
- Conftest `run` fixture: after `create_all`, inserts `SEED_STATUSES` and one `Category(name="General")`; exposes `ctx.statuses` and `ctx.categories` (built in Tasks 4 and 5; add them to the namespace there).

- [ ] **Step 1: Write the failing tests** in `test_startup.py`: `test_upgrading_to_head_adds_categories_and_statuses_and_maps_courses` (start at `0022` with one `draft`, one `published`, one `published`+`locked` course; upgrade to `0023`; assert the seven statuses and the "General" category exist, the courses carry `approved`/`draft`/`unpublished` status ids and the General category id, `locked` is untouched, column `status` is gone); `test_downgrading_to_0022_restores_the_status_text` (maps back: `approved`→`published`, everything else→`draft`; `locked` rows stay `draft`); `test_migration_seed_matches_the_app_seed` (compares labels, tones, flags, order against `SEED_STATUSES`).
- [ ] **Step 2: Run** `pytest application/tests/test_startup.py -k "categories_and_statuses or 0022 or migration_seed"` — expect FAIL.
- [ ] **Step 3: Implement** the models and `seed.py`; write migration 0023 (`revision="0023"`, `down_revision="0022"`) with `batch_alter_table` for the column changes, `uuid.uuid4().hex` ids, and an `UPDATE ... FROM`-free mapping (loop over the three old values with plain `UPDATE`s) so it runs on SQLite and the production database.
- [ ] **Step 4: Run** the three tests — expect PASS. Other academy tests fail until Task 4; that is expected here.
- [ ] **Step 5: Commit** `feat: add the Academy category and status tables`.

### Task 4: Statuses drive the course rules

**Files:**
- Create: `application/app/modules/academy/statuses/__init__.py`, `statuses/service.py`
- Modify: `repository.py`, `courses/service.py`, `admin/service.py`, `learning/service.py`, `presenters/courses.py`, `presenters/admin.py`, `web/courses.py`, `services.py`, `__init__.py` (build wiring), `templates/academy_courses.html`, `academy_course_edit.html`, `academy_course.html`, `academy_admin_course.html`, `academy_admin_courses.html`, existing tests in `tests/academy/`
- Test: `application/tests/academy/test_statuses.py`, plus updates to the existing academy tests

**Interfaces:**
- Produces `StatusService(repository)`: `async all() -> list[CourseStatus]` (active, by `sort`); `async get(status_id: str) -> CourseStatus` (raises `LookupError` if missing); `async initial() -> CourseStatus` (the one with `is_initial`); `async by_key(key: str) -> CourseStatus` (interim use only, documented as such).
- Produces repository: `status_map() -> dict[str, CourseStatus]` (all rows by id); `catalog(owner_id)` now filters on statuses with `in_catalog`; `resource_in_published_course` renamed `resource_in_catalog_course` with the same filter (update its caller in `resources/service.py`); `catalog_visible(course_id: str) -> bool`.
- `CourseService` takes a `StatusService`; `create` stores `status_id=(await statuses.initial()).id`; `publish` moves to `by_key("approved")`, `unpublish` to `by_key("draft")`, `delete_lesson`'s "last lesson of a published course" check becomes "of a course whose status has `in_catalog`"; the course view's visibility check uses `in_catalog` instead of `"published"`. `AdminService.unpublish` sets `unpublished` and `locked=True` (allowed only while the course's status has `in_catalog`), `republish` sets `approved` and `locked=False` (allowed while `locked`), `overview().published` counts courses whose status has `in_catalog`. `EnrolmentService.enrol` raises `not_published` unless the course's status has `in_catalog`.
- Presenters: `Row.status` and `Page.status` become the status label; add `Row.status_tone` and `Page.status_tone` (tone) and `Page.published` becomes `in_catalog`. `web/courses.course_page` passes `can_enrol` using `in_catalog`. Templates render the status with `badge({"label": ..., "tone": ...})` instead of the inline `badge text-bg-light`.

- [ ] **Step 1: Write the failing tests** in `test_statuses.py`: `test_initial_returns_the_one_flagged_status`, `test_get_unknown_status_raises_lookup_error`, `test_all_lists_active_statuses_in_sort_order`, `test_a_deactivated_status_is_not_listed_but_courses_in_it_still_resolve`, `test_new_courses_start_in_the_initial_status`, `test_publish_moves_to_the_catalog_status_and_unpublish_back`, `test_catalog_uses_the_in_catalog_flag_not_a_name` (flip `in_catalog` on a custom status row, the course appears or vanishes), `test_enrolment_is_refused_for_a_course_whose_status_is_not_in_catalog`, `test_admin_unpublish_locks_and_republish_restores`. In the existing academy tests, replace `course.status == "published"`/`"draft"` assertions with a helper `status_key(ctx, course)` in `conftest.py` (returns the status row's `key`); existing behaviours stay identical.
- [ ] **Step 2: Run** `pytest application/tests/academy` — expect FAIL.
- [ ] **Step 3: Implement** as listed in Interfaces. Remove `STATUS = {"draft": ...}` dictionaries from both presenters. Add to `errors.py` nothing new.
- [ ] **Step 4: Run** `pytest application/tests/academy application/tests/test_startup.py` — expect PASS.
- [ ] **Step 5: Commit** `feat: drive course visibility from status rows`.

### Task 5: Categories

**Files:**
- Create: `application/app/modules/academy/categories/__init__.py`, `categories/service.py`
- Modify: `repository.py`, `courses/service.py`, `errors.py`, `services.py`, `__init__.py`, `tests/academy/conftest.py`
- Test: `application/tests/academy/test_categories.py`

**Interfaces:**
- Produces `CategoryService(repository)`: `async choices() -> list[CategoryChoice]`; frozen `CategoryChoice(id: str, label: str)` where `label` is `"Parent"` for a childless parent and `"Parent / Child"` for a child, only for *selectable* categories (active, and every ancestor active, and not a parent with children), ordered by parent sort, name, then child sort, name. `async name_of(category_id: str) -> str` (empty string for ""/unknown; used for display). `async check(category_id: str, current: str = "") -> None` raises `Rejected("bad_category")` unless `category_id` is selectable or equals `current`.
- Produces repository: `categories() -> list[Category]` (all, ordered).
- `CourseService.create(owner_id, who, title, description, category_id)` calls `check(category_id)`; `update(..., category_id)` calls `check(category_id, current=course.category_id)`. Message `bad_category`: "Choose an active category for the course."

- [ ] **Step 1: Write the failing tests:** `test_choices_list_childless_parents_and_children_with_their_parent`, `test_a_parent_with_children_is_not_a_choice`, `test_an_inactive_category_is_not_a_choice`, `test_a_child_of_an_inactive_parent_is_not_a_choice`, `test_create_stores_the_category`, `test_create_in_a_deactivated_category_is_refused_and_stores_nothing`, `test_create_with_an_unknown_category_id_is_refused`, `test_create_in_a_parent_that_has_children_is_refused`, `test_update_keeps_a_deactivated_category_that_is_unchanged`, `test_update_to_a_deactivated_category_is_refused`, `test_name_of_unknown_is_empty`.
- [ ] **Step 2: Run** `pytest application/tests/academy/test_categories.py` — expect FAIL.
- [ ] **Step 3: Implement** the service and wiring; `ctx.categories` in the conftest namespace; update existing `courses.create(...)` calls in tests to pass the seeded General category id via a `ctx.general` value.
- [ ] **Step 4: Run** `pytest application/tests/academy` — expect PASS.
- [ ] **Step 5: Commit** `feat: add categories to courses`.

### Task 6: Create Course page, README and designs

**Files:**
- Modify: `application/app/modules/academy/presenters/courses.py` (`course_fields(values, choices)` adds a `select` Field named `category_id`, label "Category", required, options from `CategoryChoice`), `web/courses.py` (pass choices into create and edit pages and forms; read `category_id` from the form with `_text`), `templates/academy_courses.html` (a "Category" column, status badge already from Task 4), `academy_course_edit.html`, `README.md`, `docs/academy/design.md` (statuses `colour` → `tone`), `system_designs/academy/data_flow.drawio` (add category, status, transition, review-event tables and the submit/review/approve flow as a second page of the diagram, marking phase 7 tables as built and the rest as planned)
- Test: `application/tests/academy/test_courses_web.py`

**Interfaces:** Consumes `CategoryService.choices()`, `name_of()`; `ui_kit.Field` select support (check `form_field` for the option format before use; if it lacks selects, extend that component with its own CSS rules rather than writing a one-off).

- [ ] **Step 1: Write the failing tests:** `test_create_course_page_offers_only_selectable_categories`, `test_creating_a_course_without_a_category_shows_the_message`, `test_creating_in_an_inactive_category_shows_the_message_and_keeps_the_values`, `test_my_courses_shows_each_status_with_its_label_and_category`, `test_edit_page_preselects_the_current_category`, `test_a_hand_made_post_with_a_foreign_category_id_gets_the_message_not_a_500`.
- [ ] **Step 2: Run** `pytest application/tests/academy/test_courses_web.py` — expect FAIL.
- [ ] **Step 3: Implement** the page changes; update the README (Academy section: menu names, categories, statuses as data, the scrolling sidebar, migration 0023 and its seed); edit the design and the drawio file.
- [ ] **Step 4: Run** the full suites (ui_kit, ai_kit, application) — expect PASS at or above baseline; start the app and walk Create Course (pick a category, create, see the status badge), Course Catalog (approved course appears), and the sidebar on a short window (scrolls, thin bar).
- [ ] **Step 5: Commit** `feat: pick a category and show status on Create Course`.

## Self-review
- Spec coverage: renames (Task 2); categories with parent/child, activate/deactivate and no-new-courses rule (Tasks 3, 5, 6); statuses as data with flags, seed and migration mapping (Tasks 3, 4); staff see status of their courses (Tasks 4, 6); scrolling sidebar (Task 1). Transitions, review events, feedback, reviewers, dates, the Admin dropdown and Category Management are phases 8 and 9 by design.
- The interim `by_key` use is the one named exception to "flags, not names" and is removed in phase 8.
