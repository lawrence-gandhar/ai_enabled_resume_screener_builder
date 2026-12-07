# Staff Learning: remove Domains

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Staff Learning Domains section is gone: no Domains menu item or pages, no subject domains, no domain tables. Progress cards, the tests list and the study-material shelves are grouped by requirement, under the requirement's own title, and no page says "domain".

**Architecture:** `DomainService` and its tables go. `ProgressService` and `MaterialService` take the `RequirementDirectory` (already available through `app/module.py`) directly and group by requirement. Migration 0026 drops `staff_domain` and `staff_domain_test`. The Admin keeps Study materials and Staff progress.

**Tech Stack:** Litestar, Jinja, ui_kit components, hand-written Alembic, pytest.

**Spec:** [docs/staff_learning/design.md](../design.md), section "Revision 2026-12-07: Domains removed".

## Global Constraints
- Branch `feature/remove-staff-domains` (stacked on the unmerged `refactor/academy-shared-components`, as the git workflow requires for a linear history); ONE commit for the whole change (implementers commit per task, the controller squashes); Sonnet-only subagents; README updated.
- TEXT columns; hand-written migration `0026` (`revision="0026"`, `down_revision="0025"`, `op.f` names matching the Base naming convention, no app imports, `batch_alter_table` where SQLite needs it); upgrade drops `staff_domain_test` then `staff_domain`; downgrade recreates both empty with the exact columns, unique constraint and index from migration 0017 (read it).
- Modules never import each other; `staff_learning` imports only `app/module.py` and `shared/*`.
- Tests, results, documents and `staff_document_visible` are untouched. No result is edited.
- No page, label, audit text or message may say "domain" afterwards (the four `domain.*` audit labels stay registered in `audit_actions` only so old audit lines still read well; comment them as history-only).
- Pages keep using the shared ui_kit components and patterns (owner rule: reuse, never invent): the Category Management pages are the reference.
- Baseline on the branch before this change: application 1220 passed, 12 skipped; ui_kit 119 passed. Tests use the root venv: from `application/` `../.venv/bin/python -m pytest -q -p no:cacheprovider`. Existing tests change only where they asserted domains.

## Review Focus
- Staff dashboard and a person's page show one card per requirement the person attempted (attempts, latest, best, trend), titled with the requirement; a requirement with no attempt shows none; a deleted requirement shows none.
- Study materials: a shelf per requirement that has visible documents, none for requirements without; a document is downloadable only if it is flagged visible AND linked to an existing requirement; an unflagged or unlinked document is refused as before.
- `/learning/domains` and its sub-paths are 404 for the Admin and 403/404 for staff (as any unknown Admin address); the sidebar no longer lists Domains.
- Migration 0026 upgrades on a database that has subject domains and groupings (rows removed, tests/results/visible flags intact) and downgrades to empty tables; a fresh `alembic upgrade head` then `alembic check` shows no new drift.
- The tests list column reads "Requirement"; no word "domain" in rendered Staff Learning or Academy pages (a scan test).

---

### Task 1: Migration 0026 and the tables

**Files:**
- Create: `application/migrations/versions/0026_staff_remove_domains.py`
- Modify: `application/app/modules/staff_learning/models.py` (remove `StaffDomain`, `StaffDomainTest`), `repository.py` (remove `delete_domain`, `replace_tests`), `application/tests/test_startup.py`

**Interfaces:**
- Produces: head revision `0026`; no `staff_domain*` tables or models.

- [ ] **Step 1: Write the failing tests** in `test_startup.py`: upgrading from `0025` with one subject domain, two groupings, a visible document flag and an existing test result removes the two tables and keeps the flag and result; downgrading to `0025` recreates both tables empty with the unique constraint on `(domain_id, requirement_id)`; `alembic upgrade head` on a fresh DB has no `staff_domain` tables.
- [ ] **Step 2: Run** `pytest tests/test_startup.py -k "0026 or domain"` — expect FAIL.
- [ ] **Step 3: Implement** the migration and remove the models and repository methods (the service still imports them until Task 2, so Task 1 and Task 2 land together on the branch; keep the app importable at each commit by doing the model removal in Task 2 if needed and say so in the report).
- [ ] **Step 4: Run** the new tests — expect PASS.
- [ ] **Step 5: Commit** `feat: drop the Staff Learning domain tables`.

### Task 2: Group by requirement

**Files:**
- Modify: `staff_learning/progress/service.py` (`by_domain` becomes `by_requirement(participant_id) -> list[RequirementProgress]`; `DomainProgress` becomes `RequirementProgress(requirement_id, title, attempts, latest, best, trend)`), `materials/service.py` (`visible(requirement_id)`, `download` allowed when flagged visible and linked to an existing requirement), `presenters/dashboard.py`, `presenters/materials.py` (`shelf(title, key, documents)`), `presenters/tests.py` (column label "Requirement"), `web/staff.py`, `services.py`, `__init__.py` (services built with the `RequirementDirectory`; no `DomainService`), `staff_learning/web/admin.py` (person page cards), templates that mention domains
- Delete: `staff_learning/domains/` (service, package)
- Test: `tests/staff_learning/test_progress.py`, `test_materials.py`, `test_staff_web.py`, `conftest.py`

**Interfaces:**
- Consumes: `RequirementDirectory.list()` and `.find(id)` (objects with `id`, `title`).
- Produces: `ProgressService.by_requirement`, `MaterialService.visible(requirement_id) -> list[StudyDocument]`, `Shelf(title, table)` unchanged shape; `Services` has no `domains`.

- [ ] **Step 1: Write the failing tests** for each Review Focus line about cards, shelves and downloads (progress per requirement incl. none for unattempted and deleted requirements; shelf only for requirements with visible documents; download refused for unflagged or unlinked documents), the tests list header "Requirement", and the dashboard and person page showing requirement-titled cards.
- [ ] **Step 2: Run** the staff_learning tests — expect FAIL.
- [ ] **Step 3: Implement**; keep behaviours and URLs for everything except the domain pages (Task 3).
- [ ] **Step 4: Run** `tests/staff_learning` — expect PASS.
- [ ] **Step 5: Commit** `refactor: group Staff Learning progress and materials by requirement`.

### Task 3: Remove the Domains pages and menu item

**Files:**
- Modify: `staff_learning/web/admin.py` (remove `DomainController`, its helpers and presenters), `presenters/admin.py` (remove `domain_fields`, `domains_table`, `tests_list`), `__init__.py` (navigation without Domains; `audit_actions` keep the four `domain.*` labels with a history-only comment)
- Delete: `templates/learning_domains.html`, `templates/learning_domain.html`, `tests/staff_learning/test_domains.py`
- Test: `tests/staff_learning/test_admin_web.py`, a scan test `tests/staff_learning/test_no_domains.py`

- [ ] **Step 1: Write the failing tests:** the Admin sidebar has no "Domains" and still has Study materials and Staff progress; `/learning/domains`, `/learning/domains/anything` and a POST to them are 404 for the Admin and refused for staff; a scan over the rendered Admin and staff Staff Learning pages and the Academy pages (use the fixtures the existing web tests have) finds no "domain" (case-insensitive) outside the audit log page.
- [ ] **Step 2: Run** them — expect FAIL.
- [ ] **Step 3: Implement** the removals.
- [ ] **Step 4: Run** `tests/staff_learning` and `tests/academy` — expect PASS.
- [ ] **Step 5: Commit** `refactor: remove the Staff Learning Domains pages`.

### Task 4: Docs and full check

**Files:**
- Modify: `README.md` (feature table row, roles table, Staff Learning steps 2 and 5, the layout and "building blocks" lines that name the Domains pages, the notes about domain progress and the migration list: add 0026), `docs/staff_learning/design.md` (an "As built" line under the revision), `docs/staff_learning/plans/2026-12-04-staff-learning.md` (a one-line note at the top that Domains were removed on 2026-12-07), `docs/academy/plans/2026-12-05-academy-phase-10-shared-components.md` (a one-line note that the Domains pages were removed and Category Management is the reference), `system_designs/staff_learning/data_flow.drawio` (remove or relabel the four mentions of domains so the diagram states what is true; keep the XML valid and other pages unchanged; never touch a `.bkp` file)
- Test: full suites

- [ ] **Step 1: Update** the files above; grep `README.md`, `docs/`, `system_designs/` for "domain" and fix every remaining claim about the Staff Learning Domains (the word may remain in unrelated technical senses such as "DNS domain" or the history lines).
- [ ] **Step 2: Run** the full application suite and ui_kit — expect baseline minus the deleted domain tests plus the new ones, all passing.
- [ ] **Step 3: Commit** `docs: describe Staff Learning without Domains`.

## Rulings
- Task 1 and Task 2 may land as one commit if the app is not importable between them.
