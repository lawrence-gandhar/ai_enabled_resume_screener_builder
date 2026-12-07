# Academy phase 10: the older pages on the shared components

> Note (2026-12-07): the Staff Learning Domains pages named below were removed; the Category Management pages are now the reference pattern.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every Academy page built in phases 2 to 8 uses only the shared ui_kit components and the Domains page patterns: shared `table` with icon-only actions, `form_field` and `form_actions` in a `card`, `badge`, `empty_state`; no hand-written tables, inline styles, inline handlers or raw badge spans. Behaviour, addresses, rules and permissions do not change.

**Architecture:** First fill the two component gaps once (`form_field` types `checkbox` and `file`; a `progress` component), then convert the pages in groups. Row actions that change data become `Action(post=, target=, confirm=)` answered with `redirect(...)` (HX-Redirect) or `refused(...)` from `service_kit.web`, as the Domains routes do; forms that carry fields stay forms.

**Tech Stack:** Litestar, Jinja, ui_kit macros and dataclasses (`Table`, `Column`, `Action`, `Actions`, `Badge`, `Field`), HTMX, pytest.

**Spec:** [docs/academy/design.md](../design.md), "Phase 10: the older Academy pages on the shared components".

## Global Constraints
- Branch `refactor/academy-shared-components` (cut from up-to-date `main`); linear history; ONE commit for the phase (implementers commit per task, the controller squashes); Sonnet-only subagents; README updated.
- Reference pattern, copied not reinvented: `staff_learning/templates/learning_domains.html`, `learning_domain.html`, `staff_learning/presenters/admin.py` (`domains_table`, `staff_table`), `staff_learning/web/admin.py`; phase 9 pages (`academy_admin_categories.html`, `academy_admin_category.html`, `academy_admin_courses.html`) show the same pattern inside Academy. Where a needed pattern does not exist, report it; do not improvise.
- No hand-written `<table>`, no `style=` attributes, no `on*=` handlers (the CSP `default-src 'self'` blocks both), no raw `badge` spans, no text-and-icon row buttons (row actions are icon-only with `title` and `aria-label` through the shared table); page-level buttons are `btn btn-light ui-button` (secondary) or `btn btn-primary ui-button` (primary) with icon and label, as on the Domains pages.
- Routes, URLs, form field names, query parameters, validation, permissions, audit labels and what each page shows are unchanged. A route that changes from a plain form post to an HTMX row action keeps its service call and rules and answers with `redirect(url)` on success and `refused(request, message)` on refusal; its old behaviour is pinned by tests before the change.
- Every POST keeps CSRF (HTMX posts get the `x-csrftoken` header from `layout.html`; plain forms keep the hidden `_csrf_token`). Escape all output.
- Unused macros (`post_button`, `progress_bar`, `rating_form`, `move_form`, `comment_list`) and the `confirm` component are removed only when nothing uses them after the move.
- Baseline on main: application 1184 passed, 12 skipped; ui_kit 109 passed. Tests use the root venv: from `application/` `../.venv/bin/python -m pytest -q -p no:cacheprovider`; from `shared/ui_kit/` `../../.venv/bin/python -m pytest -q -p no:cacheprovider`. Existing tests change only where the markup they assert changes; keep the behaviour assertions.

## Review Focus
- Every converted row action still works end to end (the HTMX post, the HX-Redirect target page shows the same notice or state as before) and still refuses a wrong person (an author editing another's course, a reviewer not assigned, staff on Admin routes) with the same status as before.
- A learner who is not enrolled cannot mark a lesson done; the enrol, leave and mark-done actions keep their rules.
- A `<script>` in a course title, lesson title, comment or reviewer name shows as text in every converted table and card.
- A hand-made POST for a removed route variant either keeps working or 404s as it did; no route is silently dropped without a test.
- Pages with no rows still show their empty state.

## Rulings
- The review buttons on the course pages (Approve, Request changes, and so on) stay text buttons because their words are the choice; they use `btn ui-button` inside `form_actions`.

---

### Task 1: Component gaps

**Files:**
- Modify: `shared/ui_kit/ui_kit/components/form_field/form_field.html`, `shared/ui_kit/ui_kit/models.py` (`Field` gains `checked: bool = False`), `shared/ui_kit/tests/test_components.py`
- Create: `shared/ui_kit/ui_kit/components/progress/progress.html`, `progress.css`; `ui_kit/__init__.py` export if components' data classes are exported there

**Interfaces:**
- Produces: `form_field` renders `type == "checkbox"` as `<input class="form-check-input" type="checkbox" ...{% if field.checked %} checked{% endif %}>` with its label (value kept in `field.value`) and `type == "file"` as `<input class="form-control" type="file" ...>`; `progress(done, total, caption)` macro rendering `<progress class="ui-progress" value="{{ done }}" max="{{ total }}">` plus the caption, no inline style, empty total renders value 0 max 1.

- [ ] **Step 1: Write the failing tests** in `test_components.py`: checkbox renders `type="checkbox"`, `checked` only when `checked`; file renders `type="file"`; `progress` renders `value`/`max`, never a `style=` attribute, never `max="0"`; the new CSS uses tokens only (as the existing token test does).
- [ ] **Step 2: Run** `pytest tests/test_components.py` from `shared/ui_kit` — expect FAIL.
- [ ] **Step 3: Implement** the field types and the component (own folder, CSS from `tokens.css`, registered like `bar_list` in `NAMES`).
- [ ] **Step 4: Run** the ui_kit suite — expect PASS.
- [ ] **Step 5: Commit** `feat: add checkbox and file fields and a progress component`.

### Task 2: Resources pages

**Files:**
- Modify: `application/app/modules/academy/templates/academy_resources.html`, `academy_resource_edit.html`, `web/resources.py`, `presenters/resources.py`
- Test: `application/tests/academy/test_resources_web.py`

**Interfaces:**
- Produces: the resources list is a `card` + `table(table_data)` (My resources and Shared by others as two tables) with icon-only actions Open/Download (`href`), Edit (`href`), Delete (`post`, `confirm`, answered `redirect`/`refused`); the add file and add link forms use `form_field` (`file`, `text`, `checkbox`) and `form_actions`; the edit page is a details page with `form_field` fields and the shared tick as a checkbox field, "Save changes" and a Delete header button (`hx-post`, `hx-confirm`) as on `learning_domain.html`; kind and state badges use the `Badge` cell kind.

- [ ] **Step 1: Write the failing tests:** both lists render through `ui-table__action` icon buttons with `title` attributes (no text-labelled row buttons, no raw `<table>`/badge span); add file/link forms keep their field names and refusals; delete via the row action redirects and removes, refuses when the resource is in use with a message; edit saves; `<script>` in a title is escaped; empty states.
- [ ] **Step 2: Run** `pytest tests/academy/test_resources_web.py` — expect FAIL.
- [ ] **Step 3: Implement**; keep service calls unchanged.
- [ ] **Step 4: Run** `tests/academy` — expect PASS.
- [ ] **Step 5: Commit** `refactor: build the Academy resource pages from shared components`.

### Task 3: Create Course and Edit course

**Files:**
- Modify: `templates/academy_courses.html`, `academy_course_edit.html`, `web/courses.py`, `presenters/courses.py`, `templates/academy_actions.html` (only what Task 3 empties out)
- Test: `application/tests/academy/test_courses_web.py`

**Interfaces:**
- Produces: Create Course = Add card (`form_field` title, description, category select; primary "Create course") then `table(table_data)` of the author's courses with a status `Badge`, latest feedback as the `Stacked` cell, icon Open (edit page); Edit course = details page with `form_field` fields in "Details", the lessons as a `table` (title, resource, icon actions Move up/Move down/Delete via `post`+`target`, answered `redirect`), the add-lesson card via `form_field` (resource select), Submit/Withdraw as header buttons, Delete as a header button (`hx-post`, `hx-confirm`), the timeline unchanged.

- [ ] **Step 1: Write the failing tests** pinning every old behaviour on the new markup (create, edit lock, add/move/delete lesson, submit, withdraw, author delete rules, escaped titles, empty state) plus the icon-only markup.
- [ ] **Step 2: Run** `pytest tests/academy/test_courses_web.py` — expect FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/academy` — expect PASS.
- [ ] **Step 5: Commit** `refactor: build Create Course and Edit course from shared components`.

### Task 4: Catalog, My Learning and the course page

**Files:**
- Modify: `templates/academy_catalog.html`, `academy_learning.html`, `academy_course.html`, `web/learning.py`, `web/ratings.py`, `presenters/learning.py`, `presenters/ratings.py`
- Test: `application/tests/academy/test_learning_web.py`, `test_ratings_web.py`

**Interfaces:**
- Produces: Course Catalog and My Learning are `card` + `table`; Enrol, Open, Leave are icon actions (`post`/`href`); the course page shows lessons as a `table` with resource Open/Download and Mark done/Undo as icon actions (`post`+`target`), the lesson progress as `progress(done, total, caption)`, ratings as `form_field` (stars select, comment textarea) + `form_actions` ("Save rating"), existing ratings as a `table` or `card` list built from components (no inline `white-space` style: use the component's own CSS if multi-line comments need it, else plain text).

- [ ] **Step 1: Write the failing tests** for every behaviour (enrol rules, availability window, leave, mark done/undo, ratings save, own-course rating refused, escaped comments) on the new markup and the no-inline-style rule.
- [ ] **Step 2: Run** the two test files — expect FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/academy` — expect PASS.
- [ ] **Step 5: Commit** `refactor: build the Academy learning pages from shared components`.

### Task 5: Reviews and the Admin course page

**Files:**
- Modify: `templates/academy_reviews.html`, `academy_admin_course.html`, `web/reviews.py`, `web/admin.py`, `presenters/reviews.py`, `presenters/admin.py`, `templates/academy_actions.html`
- Test: `application/tests/academy/test_reviews_web.py`, `test_admin_web.py`

**Interfaces:**
- Produces: Reviews = `card` + `table` (title, author, status `Badge`, icon Open); Admin course page: Learners as a `table` (status `Badge`), Reviewers as a `table` with an icon Remove action (`post`, `confirm`, answered `redirect`) and an Assign card via `form_field` select + `form_actions`; Availability via `form_field` date inputs + `form_actions`; Review card = optional feedback `form_field` textarea and the action buttons as `btn btn-light ui-button` in `form_actions`; History stays the timeline; lessons list as a `table`; no inline `style`.

- [ ] **Step 1: Write the failing tests** pinning every move/assign/remove/dates behaviour and refusal on the new markup, `<script>` escaping, empty states.
- [ ] **Step 2: Run** the two test files — expect FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/academy` — expect PASS.
- [ ] **Step 5: Commit** `refactor: build the Academy review pages from shared components`.

### Task 6: Clean-up, docs and full check

**Files:**
- Modify: `templates/academy_actions.html` (delete unused macros; delete the file if empty), `shared/ui_kit/ui_kit/components/confirm/` (remove if nothing uses `data-confirm` forms), `README.md`, `docs/academy/design.md` ("As built" under Phase 10), `docs/academy/plans/2026-12-05-academy-phase-9-management.md` (note at the top that the category rename, Delete card and course list were revised after the phase 9 review and now follow the shared components)
- Test: `application/tests/academy/test_confirm_forms.py` (adjust or remove with the component), a new `test_shared_components.py` that scans every template in `academy/templates` and fails on a `<table`, `style=`, `onsubmit=`/`onclick=`, `badge text-bg` or `post_button`

- [ ] **Step 1: Write the failing test** `test_shared_components.py` (the scan) — it fails while any old markup remains.
- [ ] **Step 2: Remove** the unused macros and component; update README, design "As built" (the field types, the progress component, which routes now answer with `redirect`) and the phase 9 plan note.
- [ ] **Step 3: Run** the full application suite and the ui_kit suite — expect baseline plus the new tests, all passing.
- [ ] **Step 4: Commit** `docs: describe the shared-component Academy pages`.
