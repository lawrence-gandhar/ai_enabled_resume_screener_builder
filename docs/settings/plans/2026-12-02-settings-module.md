# Settings Module Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Admin changes the AI gateway, file limits and portal link address on one Settings page, saved in the database and applied everywhere by a **Reload settings** button, with no Docker restart.

**Architecture:** A new `settings` module owns a draft table and numbered snapshots. Save writes the draft; Reload writes a new snapshot; the web app (per request) and the worker (per job) read the latest snapshot revision. Other modules receive a `LiveSettings` through the module contract and read values through it. A gateway client in `ai_kit` takes its configuration from a provider on each call. API keys are sealed with the existing AES-256-GCM cipher, which moves to `service_kit`.

**Tech Stack:** Python 3.12, Litestar, HTMX, Jinja, SQLAlchemy async, Alembic, Celery, pytest.

**Spec:** [docs/settings/design.md](../design.md)

**Order of work:** Tasks 4, 5 and 7 use types from later-numbered tasks, so run them as 1, 2, 3, 6, 4, 5, 8, 7, 9, 10. Task 7 needs the Settings module's `build` from Task 8.

## Global Constraints

- Start-up secrets stay in `.env` and never move: `SECRET_KEY`, `DATABASE_URL`, `REDIS_URL`, the Admin password, `ENCRYPTION_KEY`, `ENCRYPTION_KEY_ID`.
- Database string columns are `Text`, no `String(n)`. Modules never import each other or the application except `app.module`. A test enforces this.
- API keys are never shown back in full, logged, audited, or put in an error message. The page shows "•••• " and the last four characters only.
- Gateway calls: `/v1/chat/completions` (chat key) and `/v1/embeddings` (embedding key); embeddings must have 768 numbers.
- Limits: file size 1 to 100 MB, CV pages 1 to 200, interview pages 1 to 1000, timeout 5 to 3600 s, context size 2048 to 131072; the portal link address is an http or https URL.
- `PORTAL_BIND` and `PORTAL_PORT` are shown read-only from the environment; the portal gets nothing from Settings.
- Audit actions: `settings.save` (names of changed fields, never values), `settings.test`, `settings.reload` (revision number; marks "anyway").
- Reload runs the connection test first and refuses on failure unless "Reload anyway" is ticked, for any failure.
- First start: with no snapshot the `.env` values apply; the draft is seeded from `.env` (keys sealed) the first time the page is opened. After the first Reload the database wins and a later `.env` edit of these values is ignored. An undecryptable key never falls back to `.env`.
- A running job keeps its settings: the worker refreshes once at the start of each job.
- UI: reusable base templates and components from `ui_kit`, per-component CSS, DRY, SOLID, microservice-like modules, desktop only. README updated with every behaviour change.
- Commits follow `.claude/skills/git-workflow`: on the current branch, `type: summary`, one change per commit, run the tests first.
- Activate first: `. .venv/bin/activate`. Baseline: ai_kit 51 passed, 1 skipped; application 581 passed, 12 skipped (about 2 minutes).

## Review Focus

1. A key never appears in the page HTML, audit detail, log lines or an error message, including after a failed Test or Reload. (Task 4 and Task 8)
2. Saving with an empty key box keeps the stored key; a first save with no stored key and an empty box leaves the key empty and Test reports it, rather than falling back to `.env`. (Task 4)
3. A stored key that cannot be decrypted shows "enter the keys again" and never uses the `.env` key. (Task 5)
4. A Reload in the middle of a job does not change that job's gateway or limits; the next job sees it. (Task 7)
5. Reload with a failing test applies nothing; "Reload anyway" applies and is audited; Reload with nothing new saved does not create a duplicate revision. (Task 4)

## File Structure

| Path | Responsibility |
|---|---|
| `shared/service_kit/service_kit/crypto.py` | `AesGcmCipher`, `Sealed`, `SecretCipher`, `DecryptionError` (moved from Data Management) |
| `shared/ai_kit/ai_kit/llm/live.py` | `GatewayConfig`, `LiveGatewayClient` (configuration read per call) |
| `shared/ai_kit/ai_kit/errors.py` | Message for stored keys that cannot be read |
| `application/app/module.py` | `LiveValues`, `LiveSettings`; `Module.live` |
| `application/app/modules/settings/models.py`, `repository.py` | Draft and snapshot tables and access |
| `application/app/modules/settings/fields.py` | The fields, their limits and validation |
| `application/app/modules/settings/service.py` | Seed, save, test, reload, status; audit |
| `application/app/modules/settings/live.py` | `SnapshotLive` (the `LiveSettings`) and `LiveView` |
| `application/app/modules/settings/web/`, `presenter.py`, `templates/settings*.html`, `permissions.py`, `__init__.py` | Page, handlers, permission, `build` |
| `application/migrations/versions/0012_settings.py` | The two tables |
| `application/app/installed.py`, `main.py`, `worker.py`, the two modules' `container.py` and `__init__.py` | Wiring |
| `shared/service_kit/service_kit/app.py` | Optional `before_request` hook on the app |
| `application/tests/settings/` | Tests of this module |

---

### Task 1: Move the cipher to service_kit

**Files:**
- Move: `application/app/modules/data_management/security/crypto.py` to `shared/service_kit/service_kit/crypto.py` (remove the `security` package if it is then empty)
- Modify: `application/app/modules/data_management/__init__.py:19`, `application/app/modules/data_management/connections/service.py:18`, `application/tests/data_management/test_crypto.py`, `application/tests/data_management/test_connection_service.py:14`

**Interfaces:**
- Produces: `service_kit.crypto` exporting `AesGcmCipher(keys: dict[str, bytes], current_key_id: str)`, `Sealed(token: str, key_id: str)`, `SecretCipher` (Protocol with `encrypt(plain, *, context) -> Sealed`, `decrypt(sealed, *, context) -> str`), `DecryptionError`. Behaviour unchanged.

- [ ] **Step 1: Point the existing tests at the new import** (`from service_kit.crypto import AesGcmCipher, DecryptionError`) and run `(cd application && pytest tests/data_management/test_crypto.py -q)`. Expected: FAIL, no module `service_kit.crypto`.
- [ ] **Step 2:** `git mv` the file; update the three imports in the application. Run `(cd application && pytest tests/data_management -q)`. Expected: PASS.
- [ ] **Step 3: Commit** `refactor: share the secret cipher through service_kit`.

### Task 2: Draft and snapshot tables

**Files:**
- Create: `application/app/modules/settings/__init__.py` (empty for now), `models.py`, `repository.py`, `application/migrations/versions/0012_settings.py` (revision `0012`, down `0011`)
- Test: `application/tests/settings/__init__.py`, `application/tests/settings/test_repository.py`; extend the model import list in `application/tests/test_text_columns.py`

**Interfaces:**
- Produces in `models.py`: `SettingDraft` (table `setting_draft`: `id` Text primary key = field name, `value` Text, `sealed_token` Text, `key_id` Text, `from_env` Boolean, `updated_at`, `updated_by` Text) and `SettingSnapshot` (table `setting_snapshot`: `id` via `primary_id()`, `revision` Integer unique, `values` JSON, `created_at`, `created_by` Text). A snapshot's `values` maps field name to `{"value": str}` or `{"token": str, "key_id": str}` for keys.
- Produces in `repository.py`: `SettingsRepository(sessions)` with `async def drafts() -> dict[str, SettingDraft]`, `async def put_drafts(rows: list[SettingDraft]) -> None` (upsert by id), `async def latest_revision() -> int` (0 when none), `async def latest_snapshot() -> SettingSnapshot | None`, `async def add_snapshot(values: dict, actor: str) -> int` (next revision, in one transaction, returns it).

- [ ] **Step 1: Write failing tests** `test_put_drafts_upserts_by_name`, `test_latest_revision_is_zero_without_snapshots`, `test_add_snapshot_numbers_revisions_in_order` (two adds return 1 then 2; `latest_snapshot().values` equals the second). Use the `settings_values` fixture and `Base.metadata.create_all` as `application/tests/interview_management/conftest.py` does.
- [ ] **Step 2:** Run `(cd application && pytest tests/settings -q)`. Expected: FAIL.
- [ ] **Step 3:** Implement models and repository following `application/app/modules/interview_management/models.py` and its repository (`service_kit.columns` helpers, `Text` columns). Write migration 0012 in the style of `0011_tests.py`.
- [ ] **Step 4:** Run `(cd application && pytest tests/settings tests/test_text_columns.py -q)`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: store setting drafts and numbered snapshots`.

### Task 3: Fields and validation

**Files:**
- Create: `application/app/modules/settings/fields.py`
- Test: `application/tests/settings/test_fields.py`

**Interfaces:**
- Produces: `KEY_FIELDS = ("chat_key", "embed_key")`; `FIELDS`, an ordered tuple of `Field(name: str, label: str, section: str, kind: str, low: int | None, high: int | None, secret: bool)` for: gateway `gateway_url`, `chat_key`, `embed_key`, `chat_model`, `embed_model`, `timeout`, `context_size`; files `max_upload_mb`, `max_pages`, `interview_max_pages`; portal `portal_url`. Section names are `"api"`, `"files"`, `"portal"`.
- Produces: `def validate(form: dict[str, str]) -> dict[str, str]` returning the cleaned values (strings, URLs without trailing slash) or raising `ai_kit.errors.Rejected("invalid", errors={field: message})` with one plain message per bad field. Key fields may be empty here (empty means "keep"); the caller decides what that means.
- Limits are exactly those in Global Constraints.

- [ ] **Step 1: Write failing tests:** `test_limits_are_enforced` parametrized over each numeric field at `low-1`, `low`, `high`, `high+1`; `test_address_must_be_http_or_https` (`ftp://x`, `x`, empty for `gateway_url` and `portal_url`); `test_trailing_slash_is_removed`; `test_models_must_not_be_blank_when_given_empty_form_values` (blank model names are refused); `test_every_bad_field_is_reported_at_once`.
- [ ] **Step 2:** Run `pytest tests/settings/test_fields.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement. Reuse the portal address check in `application/app/modules/interview_management/settings.py` as the model for the URL rule; do not import that module.
- [ ] **Step 4:** Run the same command. Expected: PASS.
- [ ] **Step 5: Commit** `feat: define the settings fields and their limits`.

### Task 4: The settings service

**Files:**
- Create: `application/app/modules/settings/service.py`
- Test: `application/tests/settings/test_service.py`

**Interfaces:**
- Consumes: `SettingsRepository` (Task 2), `fields.validate` and `KEY_FIELDS` (Task 3), `service_kit.crypto.SecretCipher` (Task 1), `service_kit.audit.service.AuditService.record(actor, action, target, outcome, detail)`, `ai_kit.llm.live.GatewayConfig` (Task 6; build Task 6 first if running tasks out of order, otherwise define `GatewayConfig` in Task 6 and stub it here).
- Produces: `Tester = Callable[[GatewayConfig], Awaitable[str | None]]` (returns a `ModelError` code or `None`). Class `SettingsService(repository, cipher, audit, defaults: dict[str, str], tester: Tester)` where `defaults` holds the `.env` values by field name, keys in plain text. Methods:
  - `async def draft() -> Draft`: on first call with no drafts, seed from `defaults` (keys sealed, `from_env=True`) and return it.
  - `async def save(actor: str, form: dict[str, str]) -> Draft`: validates; an empty key box keeps the stored key; stores sealed keys with context `f"setting:{name}"`; sets `from_env=False` on changed fields; audits `settings.save` with changed field names only. Raises `Rejected` with field errors.
  - `async def test(actor: str) -> str | None`: tests the draft values, audits `settings.test`.
  - `async def reload(actor: str, *, anyway: bool = False) -> int`: tests first; on failure raises `Rejected("test_failed", errors={"reload": <message code>})` unless `anyway`; writes one snapshot of the draft; returns the revision; does not write a new snapshot when the draft equals the latest snapshot; audits `settings.reload` with the revision and `anyway`.
  - `async def status() -> Status` with `live_revision: int`, `pending: bool` (draft differs from latest snapshot), `embed_model_changed: bool` (draft embed model differs from latest snapshot's).
  - `Draft` is a read-only view: `values: dict[str, str]` where key fields are `"•••• " + last four` (empty string when no key), and `from_env: frozenset[str]`.

- [ ] **Step 1: Write failing tests** with a real SQLite repository, a real `AesGcmCipher({"k": b"k" * 32}, "k")`, a recording audit and a fake `tester`: `test_first_draft_is_seeded_from_env_with_keys_sealed`, `test_empty_key_box_keeps_the_stored_key`, `test_first_save_with_no_key_and_empty_box_leaves_key_empty`, `test_new_key_replaces_the_stored_one`, `test_save_applies_nothing_until_reload` (latest revision stays 0), `test_reload_writes_a_snapshot_with_sealed_keys` (no plain key in the stored JSON), `test_failed_test_blocks_reload`, `test_reload_anyway_applies_and_is_audited`, `test_reload_without_changes_makes_no_new_revision`, `test_embed_model_change_is_reported`, `test_keys_never_appear_in_audit_detail_or_draft_values`.
- [ ] **Step 2:** Run `pytest tests/settings/test_service.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement. Compare drafts to snapshots by decrypted-free comparison (token/key id equality is enough because unchanged keys keep their token).
- [ ] **Step 4:** Run the same command. Expected: PASS.
- [ ] **Step 5: Commit** `feat: save, test and reload settings`.

### Task 5: Live settings and the live view

**Files:**
- Modify: `application/app/module.py` (add `LiveValues`, `LiveSettings`, and `live: LiveSettings | None = None` on `Module`)
- Create: `application/app/modules/settings/live.py`
- Test: `application/tests/settings/test_live.py`

**Interfaces:**
- Consumes: `SettingsRepository` (Task 2), `SecretCipher` (Task 1), `GatewayConfig` (Task 6).
- Produces in `module.py`: `LiveValues(revision: int, gateway: GatewayConfig, context_size: int, max_upload_mb: int, max_pages: int, interview_max_pages: int, portal_url: str)` frozen; Protocol `LiveSettings` with `def current() -> LiveValues`, `async def refresh() -> None`, `def view(base: T) -> T`.
- Produces in `live.py`: `SnapshotLive(repository, cipher, defaults: dict[str, str])` implementing `LiveSettings`. `current()` is synchronous and returns the cached values (built from `defaults` as revision 0 until a snapshot exists). `refresh()` reads `latest_revision()` (one query) and reloads only when it changed. If a key cannot be decrypted, the keys in `gateway` are empty and `gateway.keys_unreadable` is `True`. `view(base)` returns a `LiveView` whose attributes `max_upload_mb`, `max_pages`, `interview_max_pages`, `portal_url`, `llm_context_size` and `text_limit` (`context_size * 2`) come from `current()` and every other attribute from `base`.

- [ ] **Step 1: Write failing tests:** `test_values_come_from_env_defaults_before_any_snapshot`; `test_refresh_picks_up_a_new_revision`; `test_refresh_does_not_reload_when_the_revision_is_unchanged` (count repository snapshot reads); `test_snapshot_wins_over_env_after_reload`; `test_undecryptable_key_marks_keys_unreadable_and_never_uses_env_keys`; `test_view_reads_live_values_and_passes_other_attributes_to_base`; `test_view_text_limit_follows_context_size`.
- [ ] **Step 2:** Run `pytest tests/settings/test_live.py -q`. Expected: FAIL.
- [ ] **Step 3:** Implement; keep `LiveView` to a small `__getattr__` mapping so call sites need no change.
- [ ] **Step 4:** Run the same command. Expected: PASS.
- [ ] **Step 5: Commit** `feat: read settings live from the latest snapshot`.

### Task 6: A gateway client that reads its configuration per call

**Files:**
- Create: `shared/ai_kit/ai_kit/llm/live.py`
- Modify: `shared/ai_kit/ai_kit/errors.py` (add `"model_keys_unreadable": "The stored API keys cannot be read. Enter them again in Settings."`)
- Test: `shared/ai_kit/tests/test_live_gateway.py`

**Interfaces:**
- Produces: `GatewayConfig(url: str, chat_key: str, embed_key: str, chat_model: str, embed_model: str, timeout: int, keys_unreadable: bool = False)` frozen dataclass. `LiveGatewayClient(provider: Callable[[], GatewayConfig], transport: httpx.AsyncBaseTransport | None = None)` implementing `LanguageModel`, `Embedder` (with a `model` property returning the current embedding model) and `ModelStatus`. Each call asks `provider()`; when the returned config differs from the last, a new `GatewayClient` (existing, in `ai_kit/llm/gateway.py`) is built. When `keys_unreadable`, every call raises `ModelError("model_keys_unreadable")`.

- [ ] **Step 1: Write failing tests** (reuse the `httpx.MockTransport` style of `test_gateway.py`): `test_a_changed_config_is_used_on_the_next_call` (address and model change between two calls), `test_an_unchanged_config_reuses_the_client`, `test_unreadable_keys_raise_their_own_code`, `test_model_property_follows_the_config`.
- [ ] **Step 2:** Run `(cd shared/ai_kit && pytest tests/test_live_gateway.py -q)`. Expected: FAIL.
- [ ] **Step 3:** Implement; the module must not import the application (`test_independence.py` checks).
- [ ] **Step 4:** Run `(cd shared/ai_kit && pytest -q)`. Expected: all pass, 1 skipped.
- [ ] **Step 5: Commit** `feat: a gateway client whose configuration can change between calls`.

### Task 7: Live values reach the modules, the web app and the worker

**Files:**
- Modify: `application/app/installed.py`, `application/app/main.py:56` and `:44-52`, `application/app/worker.py`, `shared/service_kit/service_kit/app.py` (add optional `before_request: Callable | None = None` passed to `Litestar`), `application/app/modules/resume_builder/__init__.py`, `container.py`, `application/app/modules/interview_management/__init__.py`, `container.py`, `application/app/modules/interview_management/web/documents.py:60`, `application/app/modules/resume_builder/web/people.py:90`
- Test: `application/tests/settings/test_wiring.py`

**Interfaces:**
- Consumes: `LiveSettings`, `Module.live` (Task 5), `LiveGatewayClient`, `GatewayConfig` (Task 6), `SettingsService`/module `build` (Task 8; this task can use a stub module returning `Module(..., live=<SnapshotLive>)` until then, or be done after Task 8).
- Produces: `build_modules(...)` builds the Settings module first and passes its `live` to the others as `live=` build argument. Each module's `build_services(settings, ..., live)` uses `live.view(settings)` wherever it passed `settings`, and `LiveGatewayClient(lambda: live.current().gateway)` instead of `gateway_client(settings)` when no `embedder`/`model` is supplied (test fakes keep working). `async def refresh_live(installed: list[Module]) -> None` in `installed.py` refreshes the one module that has `live`. The web app calls it from a `before_request` hook (skipping `/static` and `/health`); the worker calls it once in `_run` after building the modules, before running the job. `create_app` keeps `state["settings"]` and adds `state["live"]`; the two upload-hint pages read `request.app.state.live.current().max_upload_mb`. The request-size cap in `main.py` uses the 100 MB ceiling, not the chosen limit.

- [ ] **Step 1: Write failing tests:** `test_service_sees_a_new_upload_limit_after_refresh` (a document service rejects a 2 MB file after the limit is lowered to 1 and refreshed; accepts before); `test_gateway_client_follows_a_reload` (a recorded request goes to the new address after a Reload); `test_a_job_keeps_its_settings_while_a_reload_happens` (start a fake job handler that reads `live.current()` before and after a Reload made mid-job; both reads equal; the next job's read shows the new revision); `test_web_requests_refresh_before_handling` (change the revision, next request sees it); `test_request_size_cap_is_the_ceiling_not_the_chosen_limit`.
- [ ] **Step 2:** Run `(cd application && pytest tests/settings/test_wiring.py -q)`. Expected: FAIL.
- [ ] **Step 3:** Implement the wiring as described. Existing application tests that pass `embedder`, `model` and `model_status` fakes must not change.
- [ ] **Step 4:** Run `(cd application && pytest -q)`. Expected: all pass (about 2 minutes).
- [ ] **Step 5: Commit** `feat: modules, web and worker read settings live`.

### Task 8: The Settings page

**Files:**
- Create: `application/app/modules/settings/permissions.py`, `presenter.py`, `web/__init__.py`, `web/settings.py`, `templates/settings.html`, `templates/settings_form.html`; fill in `__init__.py` with `build`
- Modify: `application/app/modules/__init__.py` (export `settings`), `application/app/installed.py` (list order, Settings first), `application/tests/test_application.py` (add `"settings"` to `NAMES`, `/settings` to the menu test paths)
- Test: `application/tests/settings/test_web.py`

**Interfaces:**
- Consumes: `SettingsService` (Task 4), `SnapshotLive` (Task 5), `fields.FIELDS` (Task 3).
- Produces: `build(settings, resources) -> Module` named `"Settings"`, navigation `(("Settings", "/settings", "la-cog"),)`, audit actions `{"settings.save": "Saved settings", "settings.test": "Tested the AI gateway", "settings.reload": "Reloaded settings"}`, `live=SnapshotLive(...)`, dashboard section "Settings" with a tile for the live revision and a warning tile when a draft is pending, no jobs. `Permission.MANAGE_SETTINGS = "manage_settings"`. Controller path `/settings`: `GET /` page; `POST /` save (HTMX swap of the form, field errors like `interview_test_form.html`); `POST /test` shows the result message only; `POST /reload` with an optional `anyway` field, redirects with a notice or shows the refusal with a "Reload anyway" tick box. Layout follows the sketch in the design: three sections, "from .env" marks, key fields showing the mask and a Replace box, a "Saved changes are not applied yet" banner, read-only "Listens on" line from the environment, and a notice that `.env` is ignored for these values after the first Reload. Warn on Reload when the embedding model changed.

- [ ] **Step 1: Write failing tests** (sign in like `application/tests/interview_management/test_web.py`): `test_page_shows_three_sections_and_masked_keys`; `test_page_never_contains_a_full_key` (assert the saved key text is absent from the HTML after saving and after a failed test); `test_save_shows_a_not_applied_banner`; `test_save_with_bad_values_shows_field_errors`; `test_reload_applies_and_clears_the_banner`; `test_failed_test_blocks_reload_and_anyway_applies`; `test_embedding_model_change_warns_to_vectorize_again`; `test_portal_bind_and_port_are_read_only`; `test_audit_has_no_keys`; `test_page_needs_admin`.
- [ ] **Step 2:** Run `(cd application && pytest tests/settings/test_web.py -q)`. Expected: FAIL.
- [ ] **Step 3:** Implement using the shared templates and components (`layout/layout.html`, `page_header`, `card`, `form_field`, `form_actions`) and the controller pattern of `application/app/modules/interview_management/web/setup.py`. No new CSS unless a component needs it, and then in that component's own file.
- [ ] **Step 4:** Run `(cd application && pytest tests/settings tests/test_application.py tests/test_text_columns.py -q)`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: add the Settings page`.

### Task 9: Documents, README and `.env`

**Files:**
- Modify: `README.md`, `.env.example`, `compose.yaml` (comments only), `docs/architecture.md`, `docs/settings/design.md` (status line: approved 2026-12-02), `docs/resume_builder/design.md` and `docs/interview_management/design.md` (the "AI gateway connection" and settings mentions now point to Settings)
- Test: `application/tests/test_compose.py` stays green

- [ ] **Step 1:** README: a "Settings" section (what the page does, Save versus Reload, first-start seeding from `.env`, keys stay masked, `.env` ignored for these values after the first Reload, bind and port need `.env` and a restart); change "Connect the AI gateway" to say the `LLM_*`, `MAX_UPLOAD_MB`, `MAX_PAGES`, `INTERVIEW_MAX_PAGES`, `PORTAL_URL` values in `.env` are first-start defaults; update the settings table and troubleshooting rows to mention Settings. Delete `SHORTLIST_SIZE` from `.env.example`; reword the `LLM_*` and limits comments there.
- [ ] **Step 2:** `docs/architecture.md`: add the Settings module to the diagram and module list and note that the cipher now lives in `service_kit`.
- [ ] **Step 3:** Run `(cd shared/ai_kit && pytest -q) && (cd application && pytest -q)`. Expected: all pass.
- [ ] **Step 4: Commit** `docs: describe the Settings module and first-start defaults`.

### Task 10: Run it for real

- [ ] **Step 1:** `docker compose up -d --build`; open `http://localhost:8000/settings` signed in as the Admin.
- [ ] **Step 2:** Confirm the draft shows the `.env` values marked "from .env" with masked keys; press **Test connection** (expected: success); press **Reload settings** (expected: revision 1, banner gone).
- [ ] **Step 3:** Change the chat model to a name the gateway does not have; Save; Reload (expected: refused with the "does not offer the configured model" message); restore it.
- [ ] **Step 4:** Lower the largest file size to 1 MB, Reload, upload a larger PDF on **Documents** without restarting (expected: "The file is too large."); restore it.
- [ ] **Step 5:** Start a CV analysis, Reload with a changed model during it, and check the worker log shows the running job finished and the next one used the new model. Confirm the gateway portal shows traffic from both.
- [ ] **Step 6:** Report anything that failed with the output. No commit.
