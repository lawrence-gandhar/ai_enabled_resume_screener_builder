# Stage 4: Participants and Portal Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Admin creates accounts for staff and candidates, assigns them to requirements and copies each link; they sign in on a separate portal and see their assigned tests.

**Architecture:** The shared web app takes its sign-in from the caller, so the same code serves the Admin app and a portal that accepts participant accounts only. A `participants` package in `interview_management` holds accounts, assignments and the portal pages. `app/portal.py` builds the portal; a `portal` service runs it on port 8001.

**Tech Stack:** Python 3.12, Litestar, HTMX, SQLAlchemy, Alembic, scrypt (`hashlib`), Redis, Docker Compose, pytest.

**Spec:** [docs/interview_management/design.md](../design.md), stage 4.

## Choices made in this plan

| Choice | Why |
|---|---|
| A test link opens a page saying the test is not open yet. **Start**, test settings and results come in stage 5. | Nothing can be taken until stage 5 |
| A username cannot be changed after the account is created | It names the person in the audit log |
| Passwords need at least 8 characters; generated ones have 12 | Not set by the design |
| The portal blocks after 5 failed logins for one username from one address, or 50 from one address, for 15 minutes | One person's mistakes must not lock out others behind the same address |
| The portal shows a test's title only | A requirement's description and skill lines are internal |
| The portal has its own `PORTAL_COOKIE_SECURE` | The Admin page can stay on plain HTTP while the portal is behind HTTPS |
| The portal uses the same database login and Redis password as the web app | A restricted database account is not in the design. A break-in on the portal could read CVs and stored connections (passwords stay encrypted) |

## Global Constraints

- Admin does everything, including creating accounts. Participants are typed in by hand, never imported from People. No email is sent.
- Participant: name, username, type (Staff or Candidate), password typed or generated and shown once. The Admin can reset the password, disable and delete.
- Passwords are stored hashed with scrypt and never logged or audited.
- The portal has its own session cookie and session store, accepts participant accounts only, and is given neither `ENCRYPTION_KEY` nor the Admin password. A participant cannot take the Admin's username.
- Disabling, deleting or resetting a password takes effect on the next request.
- A link opens one assigned test and still requires that participant's own login.
- Portal pages: log in, My tests, the test. No Admin page exists on the portal.
- The portal listens on this computer only until `PORTAL_BIND` is set. No HTTPS server is included.
- Deleting a requirement hides its assignments. Deleting a participant deletes their assignments.
- Database string columns are `Text`. Modules never import each other. Each UI component has its own CSS file. Templates are named `interview_*.html`. Admin actions and logins go to the audit log. README updated with every behaviour change.
- Commits follow `.claude/skills/git-workflow`: on the current branch, `type: summary`.
- Before Task 1 the working tree is clean (the upload-limit change is committed). Activate with `. .venv/bin/activate`. Baseline: ui_kit 53 passed; ai_kit 43 passed, 1 skipped; application 415 passed, 9 skipped.

## Review Focus

1. A signed-in participant who is reset, disabled or deleted is signed out on the next request. (Task 5)
2. Someone else's link, a removed assignment or a deleted requirement shows no test, and offers Log out. (Task 5)
3. A link opened while signed out returns there after login; a crafted return address (`//host`, `https://…`) never leaves the portal. (Tasks 1 and 5)
4. One person's failed logins do not block others at the same address; repeated guessing is blocked. (Tasks 1 and 5)
5. `  Asha@X.com ` logs in as `asha@x.com`; a second account differing only in case is refused. (Tasks 2 and 5)

## File Structure

`IM` is `application/app/modules/interview_management`.

| Path | Responsibility |
|---|---|
| `shared/service_kit/service_kit/{config,app,permissions}.py`, `auth/*`, `templates/login.html` | Sign-in supplied by each service |
| `IM/participants/passwords.py` | Hashing and generating passwords |
| `IM/participants/service.py` | Accounts |
| `IM/participants/assignments.py` | Who takes which requirement's test, and their links |
| `IM/participants/authenticator.py` | Participant sign-in |
| `IM/web/participants.py`, `IM/presenters/participants.py`, `IM/templates/interview_participant*.html` | Admin pages |
| `IM/web/portal.py`, `IM/templates/interview_portal*.html` | Portal pages |
| `shared/ui_kit/ui_kit/components/copy_field/` | A value with a Copy button |
| `application/app/portal.py` | Builds the portal |
| `application/migrations/versions/0010_participants.py` | Schema |
| `compose.yaml`, `.env.example` | The `portal` service and its settings |

---

### Task 1: Each service supplies its own sign-in

No change to what the Admin sees.

**Files:**
- Modify: `shared/service_kit/service_kit/config.py`, `app.py`, `permissions.py`, `auth/{service,controller,guards,limiter}.py`, `templates/login.html`; `application/app/main.py`
- Test: `application/tests/test_web_app.py`

**Interfaces (produces):**
- `config.CoreSettings(BaseSettings)`: `environment, secret_key, database_url, redis_url, cookie_secure`, with today's validators. `ServiceSettings(CoreSettings)` adds `admin_username, admin_password`. `load` and `build_resources` accept `CoreSettings`.
- `Actor(name: str, is_admin: bool = False, session_id: str = "")`. Login stores `session_id or name` in `session["user"]`.
- `Authenticator` protocol, all async: `verify(username, password) -> Actor | None`, `actor_for(session_id: str | None) -> Actor | None`, `known_name(username) -> str`. `require(...)` returns an async guard.
- `LoginLimiter.attempt(key: str, limit: int = MAX_ATTEMPTS) -> bool`.
- `Product` gains: `sign_in_target: str = "session"` (audit target of login and logout); `return_to: str = ""` (regex a return path must fully match; empty means none); `login_limits: Callable[[str, str], list[tuple[str, int]]]` from client and username, default `[(client, 5)]`. Every pair is counted, login is blocked if any is over, success resets the first key only.
- `create_web_app(..., *, authenticator, permissions=None, shared_handlers=(audit_log,), session_namespace="sessions", ...)`. `main.py` passes `EnvAdminAuthenticator`.
- With `return_to` set, `redirect_to_login` goes to `/login?next=<path>` for a matching GET path; the form posts `next` in a hidden field; login (and `GET /login` when signed in) redirects to a matching `next`, otherwise `/`.

- [ ] **Step 1: Write the failing tests** against `create_web_app` with a stub authenticator (one account, `session_id="stamp-1"`), `MemoryStore`, `MemoryLoginLimiter` and one guarded route `/t/{id}`:
  - `test_a_service_signs_in_its_own_accounts`: admin credentials get 401; the stub account reaches the route.
  - `test_only_listed_shared_pages_exist`: with `shared_handlers=()`, `GET /audit` is 404.
  - `test_login_returns_to_the_requested_page` with `return_to=r"/t/[0-9]+"`.
  - `test_a_return_address_outside_the_pattern_is_ignored`, parametrized: `//evil.example`, `https://evil.example/t/1`, `/t/1/../../audit`, `/audit` all redirect to `/`.
  - `test_any_exceeded_limit_blocks_and_success_resets_only_the_first`.
- [ ] **Step 2: Run** `pytest tests/test_web_app.py` — Expected: fails, `create_web_app` rejects `authenticator`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** all three suites — Expected: pass, existing login tests unchanged.
- [ ] **Step 5: Commit** — `refactor: let each service supply its own sign-in`

---

### Task 2: Participant accounts

**Files:** Create `application/migrations/versions/0010_participants.py`, `IM/participants/{__init__,passwords,service,authenticator}.py`; modify `IM/models.py`, `IM/repository.py`, `IM/container.py`, `IM/permissions.py`; test `tests/interview_management/test_participants.py`.

**Interfaces (produces):**
- `Participant`, table `interview_participant`: `id, username (unique), name, kind ("staff" | "candidate"), password_hash, session_stamp (unique), enabled (bool, default true), created_at, updated_at`.
- `Assignment`, table `interview_assignment`: `id, participant_id (owner FK), requirement_id (indexed, no FK), created_at`; unique `(participant_id, requirement_id)`. The migration creates both tables.
- `passwords.hash_password(password: str) -> str` as `scrypt$16384$8$1$<salt hex>$<hash hex>`, 16 random salt bytes; `password_matches(password, stored) -> bool`, constant time; `generate_password() -> str`, 12 characters from letters and digits without `0 O 1 l I`.
- `normalise_username(text) -> str`: stripped and case folded. A username is valid when it matches `[a-z0-9._@-]{3,64}` after that.
- `ParticipantService(repository, audit, admin_username: str)`: `list()` by name; `get(id)` (404 "That participant no longer exists"); `create(actor, data) -> tuple[Participant, str]` (the password to show); `update(actor, id, data)` (name and kind); `reset_password(actor, id, data) -> str`; `set_enabled(actor, id, enabled: bool)`; `delete(actor, id)`. A blank password is generated. Field errors raise `Rejected(errors=...)`: "Enter the name.", "Use 3 to 64 letters, digits, dots, dashes, underscores or @.", "That username is taken." (also for the Admin's username, and for a database unique clash), "Choose Staff or Candidate.", "Use at least 8 characters.".
- Reset, disable and enable give a new `session_stamp`. `Repository.delete_participant(id)` removes assignments and the account.
- `ParticipantAuthenticator(repository)` meets Task 1's protocol: `verify` normalises the username, hashes in a thread, does the same work for an unknown username, refuses a disabled account, and returns `Actor(username, session_id=session_stamp)`; `actor_for(stamp)` returns enabled accounts only; `known_name` returns the username if it exists, else `"unknown"`.
- `Permission.MANAGE_PARTICIPANTS`. Audit actions `participant.create` "Added participant", `participant.update` "Changed participant", `participant.password` "Reset password", `participant.enable` "Enabled participant", `participant.disable` "Disabled participant", `participant.delete` "Deleted participant", `participant.assign` "Changed participants".

- [ ] **Step 1: Write the failing tests:** `test_a_password_is_stored_only_as_a_hash` (database row and audit events do not contain it); `test_a_blank_password_is_generated`; `test_every_field_is_checked`; `test_usernames_differing_only_in_case_are_taken` and `test_the_admin_username_is_taken`, with `" ADMIN "`; `test_sign_in_accepts_spacing_and_case`; `test_wrong_unknown_and_disabled_accounts_are_refused`; `test_reset_and_disable_end_earlier_sessions`; `test_deleting_removes_assignments`. Add the models to the migration table comparison.
- [ ] **Step 2: Run** — Expected: import errors.
- [ ] **Step 3: Implement**; wire `participants` into `Services`.
- [ ] **Step 4: Run** all suites — Expected: pass.
- [ ] **Step 5: Commit** — `feat: store participant accounts`

---

### Task 3: Participants page

**Files:** Create `IM/web/participants.py`, `IM/presenters/participants.py`, `IM/templates/interview_participants.html`, `interview_participant_panel.html`, `interview_participant_password.html`, `shared/ui_kit/ui_kit/components/copy_field/{copy_field.html,copy_field.css,copy_field.js}`; modify `ui_kit/models.py`, `ui_kit/__init__.py`, `components/table/table.html`, `IM/__init__.py`, `IM/web/__init__.py`, `README.md`; test `tests/interview_management/test_web.py`, `shared/ui_kit/tests/test_components.py`, `shared/ui_kit/tests/test_copy_field_js.py`.

**Interfaces (produces):**
- `ui_kit.CopyText(value: str, label: str = "Copy", kind: str = "copy")`; macro `copy_field(data)`: a read-only input and a button. The script copies with `navigator.clipboard`, else selects the text and uses `execCommand("copy")`, then shows "Copied". A table cell of kind `copy` renders it.
- `/interview/participants` (menu "Participants", icon `la-user-graduate`): search by name or username, pagination, **Add participant**. Columns Name (username beneath), Type, Status (Enabled or Disabled), actions Edit, Reset password, Disable or Enable, Delete (asks first: "Delete this participant and their test assignments?").
- Create and reset answer in the side panel with the username, the password as a `CopyText`, "This password is shown only once." and a **Done** link back to the list. No other response contains it.
- Dashboard tile "Participants".

- [ ] **Step 1: Write the failing tests:** the component escapes its value and has its CSS; the script test (headless, as `test_pick_list_js.py`) marks the button "Copied"; web tests `test_adding_a_participant_shows_the_password_once` (absent from the list and the edit panel afterwards), `test_a_refused_form_keeps_the_values_but_not_the_password`, `test_reset_disable_enable_and_delete`, `test_participant_names_are_shown_as_text`.
- [ ] **Step 2: Run** — Expected: 404 and missing component.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** all suites — Expected: pass.
- [ ] **Step 5: Commit** — `feat: manage participants from the admin pages`

---

### Task 4: Assignments and links

**Files:** Create `IM/participants/assignments.py`, `IM/templates/interview_assignments.html`; modify `IM/repository.py`, `IM/container.py`, `IM/settings.py`, `IM/web/participants.py`, `IM/presenters/{participants,requirements}.py`, `README.md`; test `tests/interview_management/test_assignments.py`, `test_web.py`.

**Interfaces (produces):**
- `InterviewSettings.portal_url: str = "http://localhost:8001"`, must start with `http://` or `https://`.
- `AssignmentService(repository, requirements, audit)`: `for_requirement(requirement_id) -> list[tuple[Assignment, Participant]]` by name; `set_for_requirement(actor, requirement_id, shown, chosen)` (those not shown stay, unknown IDs are ignored, 404 for a missing requirement); `for_participant(participant_id) -> list[tuple[Assignment, RequirementInfo]]` newest first, deleted requirements left out; `open(participant_id, assignment_id) -> RequirementInfo | None`; `counts() -> dict[str, int]` per requirement. An unchanged assignment keeps its ID.
- Test link: `portal_url` without a trailing slash, then `/tests/<assignment id>`.
- `GET /interview/requirements/{id}/participants`: card **Assigned** (name, username, status, link as `CopyText`; pages with `?assigned=`) and card **Choose participants** (pick list, search, **Save participants**; pages with `?page=`). `POST` to the same path saves. The Interviews list gains a "Participants" column and action.

- [ ] **Step 1: Write the failing tests:** `test_saving_changes_only_the_shown_participants`; `test_an_unchanged_assignment_keeps_its_link`; `test_a_deleted_requirement_is_hidden_from_its_participants`; `test_open_refuses_another_participants_assignment`; web `test_the_page_shows_each_link` (with `portal_url="https://tests.example/"` there is no double slash); `portal_url="tests.example"` stops start-up.
- [ ] **Step 2: Run** — Expected: import errors.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** all suites — Expected: pass.
- [ ] **Step 5: Commit** — `feat: assign participants and copy their test links`

---

### Task 5: The portal

**Files:** Create `application/app/portal.py`, `IM/web/portal.py`, `IM/templates/interview_portal.html`, `interview_portal_tests.html`, `interview_portal_test.html`, `interview_portal_missing.html`; modify `application/app/module.py`, `IM/__init__.py`, `application/app/modules/resume_builder/__init__.py`; test `tests/interview_management/test_portal.py`.

**Interfaces (produces):**
- `app.module.PortalPart` (frozen): `handlers: list, authenticator, permissions, state: dict, templates`.
- `resume_builder.directory(sessions) -> RequirementDirectory`; `interview_management.portal(sessions, audit, requirements) -> PortalPart`. Neither needs model, queue or file settings.
- `app.portal.create_portal(settings: CoreSettings, *, stores=None, limiter=None, health_checks=None) -> Litestar`; `build()` loads `CoreSettings`. Handlers: shared login, logout, health, static files and the portal pages; `shared_handlers=()`.
- Product: brand `("Resume Screener", "Test portal", "la-clipboard-check")`, `cookie_prefix="portal"`, `session_namespace="portal_sessions"`, `sign_in_target="test portal"`, `return_to=r"/tests/[0-9a-f]{32}"`, `login_limits` of `portal:<client>:<sha256 of normalised username>` at 5 and `portal:<client>` at 50. Login text: "Log in with the username and password you were given to see your tests." and "Ask the person who invited you if you cannot log in.", steps Log in, Test, Result.
- Permission `take_tests`, allowed to any signed-in participant.
- `GET /`: "My tests", each title with **Open**; empty: "No tests are assigned to you yet."
- `GET /tests/{assignment_id}`: the title and "This test isn't open yet. You'll be able to start it here when it is.", with **My tests**.
- Not theirs or gone: status 404, "This link doesn't open a test for this account." with **My tests**. All portal pages show the username and **Log out**, without the Admin menu or side panel.

- [ ] **Step 1: Write the failing tests** with `create_portal(load(CoreSettings, ...))` and no admin or encryption values:
  - `test_a_participant_sees_only_their_assigned_tests` (no description or skill lines in any page)
  - `test_a_link_asks_for_login_then_opens_the_test`
  - `test_a_crafted_return_address_stays_on_the_portal`
  - `test_another_account_cannot_open_a_link`, also removed assignment, deleted requirement, unknown ID
  - `test_reset_disable_and_delete_sign_the_participant_out`
  - `test_the_admin_cannot_sign_in_to_the_portal` and `test_a_participant_cannot_sign_in_to_the_admin_app`
  - `test_admin_pages_do_not_exist_on_the_portal`: `/audit`, `/connections`, `/people`, `/requirements`, `/interview/documents`, `/interview/participants`, `/interview/requirements` are 404
  - `test_the_portal_uses_its_own_cookies` (`portal_session`, `portal_csrftoken`)
  - `test_one_users_failures_do_not_block_another` and `test_the_fifty_first_attempt_from_an_address_is_blocked`
  - `test_portal_logins_are_audited_without_secrets`
- [ ] **Step 2: Run** — Expected: `ModuleNotFoundError: app.portal`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** all suites — Expected: pass, including the module import rule.
- [ ] **Step 5: Commit** — `feat: sign participants in to a separate test portal`

---

### Task 6: Run the portal

**Files:** Modify `compose.yaml`, `.env.example`, `README.md`, `docs/architecture.md`; test `application/tests/test_compose.py`.

**Interfaces (produces):**
- Service `portal`: same image; command `uvicorn --factory app.portal:build --host 0.0.0.0 --port 8000 --no-server-header`; environment exactly `DATABASE_URL`, `REDIS_URL`, `ENVIRONMENT`, `SECRET_KEY`, `COOKIE_SECURE: ${PORTAL_COOKIE_SECURE:-${COOKIE_SECURE:-true}}`, `FORWARDED_ALLOW_IPS: ${PORTAL_PROXY_IPS:-127.0.0.1}`; port `${PORTAL_BIND:-127.0.0.1}:${PORTAL_PORT:-8001}:8000`; no volumes, no `extra_hosts`; its own `portal` network, which only `postgres` and `redis` join (added after review); depends on `seeder` and `redis`; health check as `web`.
- `web` and `worker` get `PORTAL_URL: ${PORTAL_URL:-http://localhost:${PORTAL_PORT:-8001}}`.
- `.env.example`: `PORTAL_BIND=127.0.0.1`, `PORTAL_PORT=8001`, `PORTAL_URL`, `PORTAL_COOKIE_SECURE`, `PORTAL_PROXY_IPS`, each with one comment line; the last three empty or commented so defaults apply.
- README: participants, assigning, links, the portal address; opening it to other computers (HTTPS in front, `PORTAL_BIND`, `PORTAL_URL`, `PORTAL_COOKIE_SECURE=true`, `PORTAL_PROXY_IPS`); what the portal can reach in the database; settings table. `docs/architecture.md`: the portal in the diagram and rules.

- [ ] **Step 1: Write the failing test** reading `compose.yaml` with `yaml.safe_load`: the portal's environment keys equal the six above; no `volumes`; the port and command match.
- [ ] **Step 2: Run** — Expected: `KeyError: 'portal'`.
- [ ] **Step 3: Make the changes.**
- [ ] **Step 4: Run** all suites and `docker compose config --quiet` — Expected: pass, no output. Run the README's PostgreSQL tests including `alembic upgrade head`, then unset `TEST_PGVECTOR_URL`.
- [ ] **Step 5: Commit** — `feat: run the test portal on its own port`
- [ ] **Step 6: Ask the owner before starting it.** Back up as the README says, then `docker compose up -d --build` (applies migration 0010). Check `http://localhost:8001/login` answers, `http://localhost:8001/audit` is 404, and `docker compose exec portal env` shows no `ADMIN_PASSWORD` or `ENCRYPTION_KEY` (list names only, never values).
