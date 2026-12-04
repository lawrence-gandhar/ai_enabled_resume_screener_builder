# Academy phase 2: resources

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A staff member can add a PDF file or a web link as a resource, edit it, share it, delete it and download it; other staff can read what is shared. Courses (phase 3) will attach these resources.

**Architecture:** The `academy` module gets its first table (`academy_resource`, migration 0018), a `ResourceService` over the shared `Repository` and `ai_kit.files.FileStore` (own folder), and staff routes under `/academy/resources`. The module identifies the signed-in staff member through `ExamGateway.participant_id` from `app/module.py`, as `staff_learning` does, and never imports another module.

**Tech Stack:** Litestar, SQLAlchemy, hand-written Alembic migration, Jinja, ui_kit macros, pytest.

**Spec:** [docs/academy/design.md](../design.md), sections "Resources", "Rules for data", "Security" and phase 2 of "Phases".

## Global Constraints
- Database text columns are `TEXT`, no length limit; IDs come from `service_kit.columns.new_id`; no foreign key to other modules' rows (the owner is a participant ID stored as plain text).
- Files: PDF only, checked with `ai_kit.files.check_pdf(data, max_mb)` (limit is the live `max_upload_mb`), names cleaned with `clean_filename`, stored by resource ID in their own folder with `FileStore`.
- Links: only `http` and `https` with a host; shown with `target="_blank" rel="noopener noreferrer"`.
- A resource is private to its owner until **Shared**; downloads check this on every request (owner or shared). Only the owner edits or deletes; anyone else gets 404, not 403.
- Modules never import each other; the Academy imports only `app.module`, `service_kit`, `ui_kit`, `ai_kit`.
- Reusable UI in ui_kit with per-component CSS; use existing macros (`page_header`, `card`, `table`, `form_field`, `form_actions`, `empty_state`); no new component is required.
- README.md updated in the same commit; the owner wants the whole phase in ONE commit; linear history; Sonnet-only subagents; pull main before branching (done: branch `feature/academy-resources`).
- Baseline before this phase: ui_kit 97, ai_kit 114 (2 skipped), application 868 (12 skipped). Existing tests change only where this plan says so.

## Review Focus
- One staff member cannot see, edit, delete or download another's **private** resource (404), but can open a **shared** one (read and download only).
- Unsharing takes effect on the next download (no cached access).
- A non-PDF, an oversized file, a PDF with a fake name, a link such as `javascript:alert(1)` or `ftp://x`, and an empty title are all refused with a message, and nothing is stored.
- Deleting a resource deletes its file; a failed database write after saving a file leaves no stray file.
- Migration 0018 upgrades and downgrades cleanly and `migrations/env.py` knows the new models (an earlier phase missed this once).
- Titles, descriptions and links are escaped on output.

## Rulings (so the builder does not guess)
- **Shared list:** "for others to read" means the Resources page has a second card, **Shared by others** (read-only: title, description, author name, Open or Download). Attaching to courses and the "attached to a published course" access rule arrive in phase 3 and extend the same download check.
- **Delete guard:** "refuse delete while used in a lesson" cannot exist before lessons; phase 3 adds that check to `ResourceService.delete`. Note it in the code with a short comment.
- **One file per resource**, one title and an optional description; no multi-file drop.
- **Audit:** actions `resource.add`, `resource.update`, `resource.delete`, labelled "Added resource", "Changed resource", "Deleted resource"; the actor label is the staff member's name from `ExamGateway.staff_members()`, falling back to the participant ID.
- **Admin:** no Academy menu or pages yet; an Admin who types `/academy/resources` sees an empty list, never a failure (no participant ID: treated as no owner).

---

### Task 1: Storage, table and `ResourceService`

**Files:**
- Create: `application/app/modules/academy/settings.py`, `models.py`, `repository.py`, `resources/__init__.py`, `resources/service.py`, `errors.py`, `application/migrations/versions/0018_academy_resources.py`
- Modify: `application/app/config.py` (add `AcademySettings` to `Settings`), `application/migrations/env.py` (import the academy models), `application/tests/conftest.py` (`settings_values["academy_files_dir"] = str(tmp_path / "academy-files")`), `application/tests/test_text_columns.py` (import the academy models so the no-length-limit check covers them)
- Test: `application/tests/academy/conftest.py`, `application/tests/academy/test_resources.py`, plus the upgrade check in `application/tests/test_startup.py` (add a test beside the 0017 one)

**Interfaces:**
- Produces: `AcademySettings.academy_files_dir: str = "/data/academy"` and property `academy_files_path`; table `academy_resource` with model `Resource(id, owner_id, kind, title, description, url, filename, size, shared, created_at, updated_at)` (`kind` is `"file"` or `"link"`; `url` is `""` for files, `filename` is `""` for links; `shared` is a Boolean, default false; `size` an Integer, 0 for links); `Repository(SharedRepository)` in `academy/repository.py`; `ResourceService(repository, files, audit)` with
  - `async def mine(owner_id: str) -> list[Resource]` (newest first)
  - `async def shared_by_others(owner_id: str) -> list[Resource]` (shared, not owned by `owner_id`, newest first)
  - `async def visible(owner_id: str, resource_id: str) -> Resource | None` (owned, or shared; else `None`)
  - `async def add_file(owner_id, who, title, description, filename, data, max_mb) -> Resource`; raises `Rejected("bad_title" | "not_pdf" | "too_large")`
  - `async def add_link(owner_id, who, title, description, url) -> Resource`; raises `Rejected("bad_title" | "bad_link")`
  - `async def update(owner_id, who, resource_id, title, description, url, shared) -> Resource | None` (`None` when not the owner's; `url` is used only for links; same rejections for a bad title or link)
  - `async def delete(owner_id, who, resource_id) -> bool` (False when not the owner's; removes the file)
  - `async def download(owner_id, resource_id) -> tuple[str, bytes] | None` (file resources only, owner or shared; `(filename, bytes)`)
  - `MESSAGES` in `errors.py` with `bad_title` "Give the resource a title." and `bad_link` "Enter a link starting with http:// or https://.", and `message(code)` falling back to `ai_kit.errors.message` as Interview Management's `errors.py` does.
  Here `who` is the audit actor label (a string).

- [ ] **Step 1: Write the failing service tests** in `tests/academy/test_resources.py` (fixtures in `tests/academy/conftest.py`: an in-memory SQLite `Repository` and `AuditService` built as `tests/staff_learning/conftest.py` does, a `FileStore` on `tmp_path`, and the service). One behaviour per test:
  - `test_add_file_stores_the_pdf_and_lists_it_for_its_owner`: add a `%PDF-1.4 x` file; `mine("a")` has one `file` resource with the cleaned filename and `size == len(data)`; `FileStore.read(id)` returns the bytes; `mine("b")` is empty.
  - `test_add_file_refuses_a_non_pdf_a_fake_pdf_name_and_a_too_large_file`: `Rejected("not_pdf")` for `b"hello"` named `x.pdf`; `Rejected("too_large")` for data above `max_mb` (use `max_mb=1` and 1 MiB + 1 bytes); nothing listed, no file in the folder.
  - `test_add_file_and_link_refuse_an_empty_title`: `"   "` gives `Rejected("bad_title")`.
  - `test_add_link_accepts_http_and_https_and_refuses_everything_else`: parametrize `https://x.org/a` and `http://x.org` accepted; `javascript:alert(1)`, `ftp://x.org`, `//x.org`, `x.org`, `https://` refused with `Rejected("bad_link")`.
  - `test_private_resources_are_invisible_to_other_staff_and_shared_ones_are_readable`: owner `a` adds; `visible("b", id)` is `None` and `download("b", id)` is `None`; after `update(..., shared=True)` both return the resource and the file; after `update(..., shared=False)` both are `None` again.
  - `test_shared_by_others_lists_only_other_peoples_shared_resources`.
  - `test_only_the_owner_can_update_or_delete`: `update("b", ...)` and `delete("b", ...)` give `None` and `False`; the resource is unchanged and its file still exists.
  - `test_delete_removes_the_row_and_the_file`.
  - `test_update_changes_title_description_and_link_url_but_not_a_files_kind`: for a file resource the `url` argument is ignored.
  - `test_each_change_is_audited_with_the_actor_label`: `resource.add`, `resource.update`, `resource.delete` recorded with the `who` label; read through the `AuditService` as other tests do.
  - `test_a_failed_database_write_leaves_no_stray_file`: make the repository's `add` raise (a stub or monkeypatch) and assert the folder is empty afterwards.
  - In `test_startup.py`, `test_upgrading_to_head_creates_the_academy_resource_table`: run the migration to `0018` the way the 0017 test does, assert `academy_resource` and its columns exist (all `TEXT` except `size` and `shared` and the time columns), downgrade to `0017` and assert it is gone.
- [ ] **Step 2: Run** `cd application && ../.venv/bin/python -m pytest tests/academy/test_resources.py tests/test_startup.py -q`. Expected: FAIL (modules and migration missing).
- [ ] **Step 3: Implement** the settings (and add it to `Settings`'s bases), the model (tables in `academy/models.py` using `primary_id`, `created`, `updated` from `service_kit.columns`; index `owner_id`), the hand-written migration `0018` (copy the style of `0017_staff_learning.py`; `down_revision = "0017"`), the `migrations/env.py` import, the repository subclass (only queries the service needs, such as `shared_by_others`), `errors.py`, and `ResourceService`. Link check: `urllib.parse.urlsplit` with scheme in `{"http", "https"}` and a non-empty `netloc`. On a failed `add`, delete the stored file and re-raise. Mirror `interview_management/documents/service.py` for the save-then-add-then-clean-up order.
- [ ] **Step 4: Run** the same command. Expected: PASS. Then run `tests/test_text_columns.py`: PASS.
- [ ] **Step 5: Do not commit** (one commit for the phase); leave the changes in the working tree.

### Task 2: Staff pages, wiring, volume, README

**Files:**
- Create: `application/app/modules/academy/web/resources.py` (handlers), `academy/presenters/__init__.py`, `academy/presenters/resources.py` (table rows and cards), `academy/templates/academy_resources.html`, `academy/templates/academy_resource_edit.html`, `academy/services.py` (a frozen `Services` dataclass holding `exams` and `resources`)
- Modify: `application/app/modules/academy/__init__.py` (`build(settings, resources, *, exams)` builds the `FileStore`, repository, service, puts `Services` on `state["academy"]`, adds audit labels, includes the new controller; the Resources entry in `web/staff.py` moves to the new controller, keeping `Shelf`'s other pages), `application/app/installed.py` (`modules.academy.build(settings, resources, exams=interviews.exams)`), `compose.yaml` (volume `academy_files:/data/academy` on `web`, declared under `volumes:`), `Dockerfile` (create and chown `/data/academy`), `README.md`, `docs/academy/design.md` (status line), `docs/architecture.md` if it names what the Academy owns
- Test: `application/tests/academy/test_resources_web.py`; change `application/tests/academy/test_menu.py` where the Resources page's empty state text changes (below)

**Interfaces:**
- Consumes: `ResourceService` (Task 1); `ExamGateway.participant_id(session_id)` and `staff_members()`; `service_kit.web` `app_page`, `pdf_response`; `request.app.state.live.current().max_upload_mb`; `ai_kit.files.upload_hint`.
- Produces routes, all guarded `require(Permission.USE_ACADEMY, "academy")` and all resolving the owner with a helper `_me(request) -> str | None` (the participant ID; `None` for the Admin, who then sees empty lists and gets 404 on anything by ID):
  - `GET /academy/resources`: cards **My resources** (table: title with kind badge, description, shared yes/no, added date, actions Edit, Delete, and Open for a link or Download for a file), **Shared by others** (title, description, author name from `staff_members()`, Open or Download), **Add a file** (title, description, one PDF input; `upload_hint`), **Add a link** (title, description, address), and the existing **From the Admin** card linking to `/staff/materials`. Empty state text for My resources stays "You have not added any resource yet." so the menu test keeps passing.
  - `POST /academy/resources/file` (multipart: `title`, `description`, `file`) and `POST /academy/resources/link` (`title`, `description`, `url`): success redirects 303 to `/academy/resources?notice=added`; a refusal re-renders the page with status 200 and the danger message from `errors.message(code)`; a missing file shows "Choose a PDF file."
  - `GET /academy/resources/{id}/edit` and `POST /academy/resources/{id}` (`title`, `description`, `url` for links, `shared` checkbox): owner only, else 404; success redirects to `?notice=updated`.
  - `POST /academy/resources/{id}/delete`: owner only, else 404; redirects to `?notice=deleted`.
  - `GET /academy/resources/{id}/download`: file resources, owner or shared, else 404; uses `pdf_response(filename, data)`.
  - Notice texts: "Resource added.", "Resource saved.", "Resource deleted.".
  - Audit labels `{"resource.add": "Added resource", "resource.update": "Changed resource", "resource.delete": "Deleted resource"}`.

- [ ] **Step 1: Write the failing web tests** in `tests/academy/test_resources_web.py`, using the helpers and fixtures from `tests/test_staff_auth.py` and the upload/post helpers' style of `tests/interview_management/test_web.py` (`client.post(..., files=[("file", (name, data, "application/pdf"))])`, with the CSRF header those helpers set). Staff are made with `staff(admin, "sam")` and `staff(admin, "kim")` (two sessions use two `TestClient`s or sign out and in):
  - `test_a_staff_member_adds_a_pdf_and_downloads_it`: add; the list shows the title; `GET .../download` returns 200, `content-type: application/pdf`, an attachment header, and the same bytes.
  - `test_a_staff_member_adds_a_link_that_opens_in_a_new_tab_safely`: the page has the link with `target="_blank"` and `rel="noopener noreferrer"`.
  - `test_refused_uploads_and_links_show_a_message_and_store_nothing`: non-PDF, empty title, `javascript:` link; each returns 200 with the message and the list stays empty.
  - `test_private_resources_are_404_for_other_staff_and_shared_ones_are_readable`: `kim` gets 404 on `sam`'s edit, update, delete and download; after `sam` shares it, `kim` sees it under **Shared by others** with `sam`'s name, can download it, but still gets 404 on edit and delete; after unsharing, download is 404 again.
  - `test_the_owner_edits_and_deletes`: update title/description/shared; delete removes it from the list and its download is 404.
  - `test_escaping`: a title of `<script>x</script>` appears escaped (`&lt;script&gt;`) and never raw.
  - `test_academy_routes_need_a_sign_in`: signed out, each route gives 303 to `/login`.
  - `test_the_admin_sees_an_empty_resources_page_and_404_on_ids`: signed in as the env admin, `GET /academy/resources` is 200 with no failure; `GET /academy/resources/x/download` is 404.
  - `test_resource_actions_appear_in_the_audit_log_with_labels`: after add, the Admin's `/audit` shows "Added resource".
- [ ] **Step 2: Run** `cd application && ../.venv/bin/python -m pytest tests/academy -q`. Expected: FAIL (routes missing).
- [ ] **Step 3: Implement** the handlers, presenters and templates. Follow `staff_learning/web/admin.py` and its domain form for how a plain form carries the CSRF token and how POST/redirect work; follow `interview_management/web/documents.py` for reading `UploadFile` from `request.form()`. Keep `Shelf`/`MENU` for the menu; the Resources page now has its own controller method rather than `_page`. Wire `build`/`installed.py`, the volume and the Dockerfile `mkdir`/`chown`. Handlers stay thin: all rules live in the service.
- [ ] **Step 4: Run** the full suites: `(cd shared/ui_kit && ../../.venv/bin/python -m pytest -q)`, `(cd shared/ai_kit && ../../.venv/bin/python -m pytest -q)`, `(cd application && ../../.venv/bin/python -m pytest -q -p no:warnings > /tmp/app-suite.txt 2>&1; tail -3 /tmp/app-suite.txt)` (about four minutes; run it in the background and read the tail). Expected: ui_kit 97, ai_kit 114 (2 skipped), application 868 plus the new tests, 12 skipped, no failures.
- [ ] **Step 5: README and docs.** README: the Academy row and the Staff Learning section say Resources now works (add, link, share, delete, download, shared list, the Admin's materials still reachable); mention the new `academy_files` volume and the `ACADEMY_FILES_DIR` setting wherever the other file folders are documented; design status line becomes "Phases 1 and 2 built (menu, resources)".
- [ ] **Step 6: Single commit** for the whole phase, staged by path: `feat: let staff share resources in the Academy`, with the attribution line the session gives. Report the commit and test counts.
