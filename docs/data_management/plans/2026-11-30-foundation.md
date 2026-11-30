# Data Management Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Dockerised Data Management service with admin login, reusable UI components, audit, and operational basics. No database-connection features yet.

**Architecture:** A Litestar service in `services/data_management` with its own PostgreSQL database, a Celery worker and Redis. Reusable UI lives in the shared package `shared/ui_kit`. Services depend on interfaces (protocols) that are injected.

**Tech Stack:** Python 3.12, Litestar 2.x, Jinja2, HTMX 2, Bootstrap 5.3, Line Awesome 1.3, SQLAlchemy 2 (async, psycopg 3), Alembic, Celery, Redis, PostgreSQL 16, Docker Compose, pytest.

**Spec:** `docs/data_management/design.md` (delivery order step 1)

## Global Constraints

- Desktop only, 1280 px and wider.
- One folder per UI component with its own CSS file; no combined stylesheet.
- Frontend assets served by the application, never a public CDN.
- DRY and SOLID.
- All services run in Docker with volumes. Only the web port is published. Containers run as non-root.
- Admin login comes from `.env`; the password is not stored in the database.
- The service refuses to start on missing or example (`change-me`) secrets.
- Passwords and secrets never appear in logs or responses.
- Seeder is empty and safe to run repeatedly.
- No screens beyond login and a status home page until layouts are designed.
- No commits: the folder is not a git repository.

## Review Focus

1. Non-ASCII username or password at login: rejected or accepted normally, never a 500.
2. Expired or missing CSRF token on a form: 403, no action taken.
3. Redis or database down: `/health` reports 503 naming the failed part.
4. HTML in injected component data: shown as text.
5. Unexpected exception: generic message with request ID, no traceback or secret.

---

### Task 1: Settings
**Files:** `services/data_management/pyproject.toml`, `app/config.py`; test `tests/test_config.py`
**Produces:** `Settings(environment, admin_username, admin_password: SecretStr, secret_key: SecretStr, encryption_key: SecretStr, encryption_key_id, database_url, redis_url, cookie_secure)`; `load_settings(**overrides) -> Settings` raising `ConfigError` naming fields, never values.

- [x] Tests: missing value, `change-me` value, secret key under 32 characters, encryption key not base64 of 32 bytes are rejected; valid values load; error text excludes the values.
- [x] Run (fail), implement, run (pass).

### Task 2: Errors and logging
**Files:** `app/errors.py`, `app/logs.py`; test `tests/test_errors_logs.py`
**Produces:** `ErrorCode`, `AppError(code, message, status_code)`; `configure_logging()`, `JsonFormatter`, `request_id_var`, `RequestIdMiddleware`, `exception_handlers`.

- [x] Tests: log line is JSON with `request_id`; keys containing password/secret/token/key are `***`; unhandled exception returns 500 with `internal_error` and request ID only (Review Focus 5).
- [x] Run (fail), implement, run (pass).

### Task 3: Database, audit, permissions
**Files:** `app/db.py`, `app/audit/{models,repository,service}.py`, `app/security/permissions.py`, `migrations/`, `app/seed.py`; test `tests/test_audit_permissions.py`
**Produces:** `Base`, `create_engine_and_sessions(url)`; `AuditEvent`; `AuditService(repository).record(actor: str, action: str, target: str, outcome: str, detail: dict | None = None)`; `Permission`, `Actor(name, is_admin)`, `PermissionChecker.allows(actor, permission, target) -> bool`, `AdminOnlyChecker`; `seed()` doing nothing.

- [x] Tests: record persists; sensitive detail keys redacted; admin allowed, non-admin and anonymous denied; `seed()` twice succeeds.
- [x] Run (fail), implement with Alembic revision `0001` for `audit_event`, run (pass).

### Task 4: Reusable UI components
**Files:** `shared/ui_kit/pyproject.toml`, `shared/ui_kit/ui_kit/{__init__,models,assets}.py`, `ui_kit/components/<name>/` for layout, sidebar, topbar, table, pagination, offcanvas, tile, modal, form_field, toast, empty_state; `ui_kit/tokens/tokens.css`; test `shared/ui_kit/tests/test_components.py`
**Produces:** dataclasses `Column(key,label)`, `Table(id,columns,rows,empty_message)`, `Tile(label,value,icon,tone)`, `NavItem(label,href,icon,active)`, `Page(current,total,base_url)`, `Field(name,label,type,value,required,autocomplete)`; `TEMPLATE_DIR`, `STATIC_DIR`, `component_stylesheets() -> list[str]`.

- [x] Tests: each component folder has a `.html` and `.css`; table renders injected rows and empty state; HTML in data is escaped (Review Focus 4); password field never renders a value; layout links every component stylesheet and no external URL.
- [x] Run (fail), implement, run (pass).

### Task 5: Admin login and web application
**Files:** `app/auth/{service,limiter,controller}.py`, `app/home.py`, `app/health.py`, `app/main.py`, `app/templates/{login,home}.html`; test `tests/test_web.py`
**Produces:** `Authenticator.verify(username, password) -> Actor | None`, `EnvAdminAuthenticator`; `LoginLimiter` (`blocked(key)`, `fail(key)`, `reset(key)`), 5 failures per 900 s, memory and Redis versions; `create_app(settings, *, stores=None, limiter=None, health_checks=None) -> Litestar`.
Routes: `GET/POST /login`, `POST /logout`, `GET /`, `GET /health`, `/static/*`.

- [x] Tests: anonymous `/` redirects to `/login`; good login reaches `/`; bad login 401; sixth attempt 429; non-ASCII credentials give 401 (Review Focus 1); POST without CSRF is 403 (Review Focus 2); session ID changes at login; logout ends session; login and logout audited without password; `/health` 200, and 503 naming the failed check (Review Focus 3).
- [x] Run (fail), implement (server-side sessions, Litestar CSRF), run (pass).

### Task 6: Docker
**Files:** `compose.yaml`, `services/data_management/Dockerfile`, `app/worker.py`, `.env.example`, `.gitignore`, `.dockerignore`, `scripts/init_env.py`, `README.md`
**Produces:** services `web`, `worker`, `postgres`, `redis`, `migrate`, `seeder`; volumes `postgres_data`, `redis_data`; vendor assets fetched in a build stage at pinned versions.

- [x] `docker compose config` succeeds; `docker compose up -d --build` leaves web, worker, postgres, redis healthy and migrate, seeder exited 0.
- [x] Over HTTP: health 200, login works, every linked asset returns 200, audit rows exist, data survives `docker compose down` then `up`.
- [x] `.env.example` unchanged copy makes the service refuse to start.

## Execution record (2026-11-30)

Result: 41 service tests and 19 UI tests pass; the Docker stack passed end-to-end checks.
Final review: self-review by the author (no independent reviewer).

Rulings:
- `LoginLimiter` is `attempt(key)` and `reset(key)`, replacing `blocked`/`fail`, so counting is atomic.
- Added an `auth_card` component so the login page has no page-specific styling.
- Login and status pages were built without an approved layout, using only shared components.
- SQL Server, MySQL and Oracle drivers will be added to the image with their adapters (delivery step 6).

Changes after execution:
- The 12-character minimum for the admin password was removed at the product owner's request.

Open items:
- Browser errors such as a failed CSRF check show JSON, not a page.
- The login limit is per client address; behind a proxy or Docker NAT, one person's failures can lock out the admin for 15 minutes.
- After changing `SECRET_KEY`, an open browser must clear cookies or restart before logging in.
- Anonymous visits create server-side session entries that expire after 8 hours.
- Static files are sent with `no-store`.
- Python and frontend dependencies and base images are not locked to exact builds.
- No HTTPS proxy yet.
