# Data Management: Module Design

Date: 2026-11-30
Status: Approved 2026-11-30. Steps 1 and 2 are built; later screens (7.13) are still to be designed.

> **2026-11-30:** the system is now one web application with modules, replacing separate services (product owner's decision). Sections about separate deployment, a per-service API or separate containers are superseded. See `docs/architecture.md`.
Source: `system_designs/resume_builder.drawio`
Data flow: `system_designs/data_management/data_flow.drawio`

Items marked **(proposed)** were not decided by the product owner. Check these during review.

## 1. Intent

Data Management is the central place to register database connections, choose which tables and columns are exposed, build queries against them, and fetch data through pipelines. Resume Builder is its first consumer: it obtains candidate details through this module. IEMS, named in the diagram, is one configured connection and gets no special code.

## 2. Goals

- Connect to relational databases, with a structure that allows other datastores later.
- Let an admin test a connection, read its schema, and select tables and columns.
- Build and save SELECT queries from that selection.
- Run saved queries as background pipelines and store the results as JSON.
- Protect connection passwords.
- Be enterprise grade: access control, audit trail, structured logs, clear errors, automated tests.

## 3. Non-goals

- Non-relational datastores (to be designed later).
- Writing to, or changing the schema of, any connected database.
- Free-form SQL typed by a user **(proposed)**.
- Moving or synchronising whole databases **(proposed)**.
- Multi-tenancy **(proposed)**.
- Designing Auth, Resume Builder, or any other module.

## 4. Anti-goals

The module has failed, even if it works, if:

- a password appears in a log, error, API response or job message;
- any action through it modifies a source database;
- a column nobody selected shows up in results;
- adding a database engine requires changes to the query builder's callers or the pipeline;
- another module reads its tables or internal code directly.

## 5. Approaches

| Approach | Gain | Cost | Result |
|---|---|---|---|
| A. Self-contained module inside one application | One deployment, simple operations | Shares releases and downtime with the application | Chosen first, then replaced by B |
| B. Standalone service | Independent deployment and scaling, usable by any application | Service login, API versioning, network failure handling, more to operate | **Chosen**: the system is to be like microservices, with Docker-based services |
| C. Existing data-movement tool (Airbyte) | Ready-made connectors | Own password storage, heavy to operate, less control over selection and query building | Dropped |

## 6. Constraints

- The system is like microservices. Data Management is a self-contained service with its own database and one public API. Reading this as separate deployment per module is **(proposed)**.
- A Docker application: all services run in Docker, with volumes.
- A seeder exists and is empty for now.
- The admin login details come from the environment file.
- Relational databases only for now.
- Passwords are encrypted before storage and decrypted only when connecting.
- No module is designed or planned without a proper design.
- A complete web application, used from desktop browsers only.
- Backend: Python with Litestar.
- Frontend: server-rendered HTMX templates, CSS, JavaScript, Bootstrap, and Line Awesome icons.
- Supporting stack **(proposed)**: Jinja2, SQLAlchemy, Alembic, PostgreSQL for the service's own data, Celery with Redis, Docker Compose.

## 7. Design

### 7.1 Components

```
Admin screens (HTMX) ─→ Web routes ───┐
                                      ├─→ Services ─→ Engine adapters ─→ Source databases
Other services ───────→ Public API ───┘   Connections
                                          Schema catalog
                                          Query builder
                                          Pipelines (Celery workers)
                                               │
                                          Own PostgreSQL database, Redis
```

### 7.2 Engine adapters (proposed)

Engines: PostgreSQL (psycopg), MySQL and MariaDB (PyMySQL), SQL Server (pyodbc with Microsoft ODBC Driver 18), Oracle (python-oracledb).

Every adapter provides the same operations: test connection, list schemas, list tables and views, describe columns and keys, compile a query, execute it in batches. Anything engine-specific stays inside its adapter. The interface must not assume SQL in the parts that callers see, so that other datastores can be added.

### 7.3 Connections

- Fields: name, engine, host, port, database or service name, username, encrypted password, TLS settings, status.
- Saving does not require a successful test, but only a tested connection can be used **(proposed)**.
- On failure: log the technical detail and return a defined error (as in the diagram).
- A connection used by a saved query cannot be deleted; it can be disabled.

### 7.4 Password and connection security

Decided:
- Passwords are encrypted before storage and decrypted only when connecting.

Proposed:
- AES-256-GCM, a new random nonce per encryption, the connection ID as associated data.
- The key comes from a secrets manager or protected server setting, never the database. Each stored value records its key ID so keys can be rotated.
- No connection pooling to source databases: each new connection decrypts, connects, and discards the plain text. Revisit only if connection time proves a problem.
- Passwords can be replaced but never viewed. Jobs carry the connection ID only.
- TLS with certificate verification is on by default; turning it off is an audited choice.
- Connections to the application's own database are refused, and allowed hosts can be restricted by configuration.

### 7.5 Read-only access (proposed)

- The setup guide requires a database account with SELECT rights only. This is the main safeguard.
- The module only generates SELECT statements, with all values passed as parameters and all identifiers taken from the selected schema.
- Read-only transactions are used where the engine supports them.

### 7.6 Schema catalog

- Fetch schemas, tables, views, columns, types and keys.
- The admin selects tables and columns. The selection and its schema details are stored as versioned JSON.
- Nothing is selected by default, and newly discovered columns are never added automatically **(proposed)**.
- Refresh **(proposed)**: compare with the stored version and report differences. Saved queries that use a removed or type-changed column are marked invalid and cannot run until fixed.

### 7.7 Query builder (proposed)

- A query is a structured definition: tables, columns, joins (suggested from foreign keys or defined by the admin), filters with named parameters, sort order and row limit.
- It can be previewed with a small row limit.
- Definitions are stored in PostgreSQL, which is the source of truth. Compiled SQL is cached in Redis, keyed by query version and schema version, so a change never serves a stale query. A cache failure falls back to compiling again.

### 7.8 Pipelines

- A pipeline is a saved query plus parameter definitions and limits.
- Trigger **(proposed)**: on demand only, by an admin or a consuming module. Scheduling comes later.
- A run is a Celery job with states: queued, running, succeeded, failed, cancelled.
- Rows are read in batches and stored as JSON (PostgreSQL JSONB) against the run. Results become visible only when the whole run succeeds.
- Each run has a time limit, row limit and size limit. Exceeding one fails the run; results are never silently cut short.
- Temporary connection errors are retried a limited number of times. Repeating a job must not duplicate results.
- Conversion to JSON is defined for every supported type (dates in ISO 8601, decimals as strings, binary excluded).
- Retention **(proposed)**: results are deleted after 30 days, configurable per pipeline.

### 7.9 Public API

Other services call a versioned HTTP API over the internal Docker network, authenticated with a separate token for each calling service, taken from the environment **(proposed)**.

Consumers can: list pipelines available to them, start a run with parameters, check its status, and read its results in pages. They never receive connection details or SQL.

Admin work is done through the web screens (7.13). A separate admin REST API is not built **(proposed)**.

### 7.10 Access control and audit (proposed)

- Decided: the admin login details come from the environment file.
- The service provides a login screen for that single admin, with secure session cookies, CSRF protection and limits on repeated failures. The password is not stored in the database.
- The service refuses to start if the login details or secret keys are missing or left at example values.
- Auth has no design. All checks go through one permission interface (who, action, target) so that Auth can replace this login later.
- Permissions: manage connections, manage selections and queries, run pipelines, read results, view audit.
- Audit records who did what and when, for every change, test, preview, run and result read. It never stores passwords or row data.

### 7.11 Errors and operations (proposed)

- Defined errors with stable codes, including: connection failed, authentication failed, TLS failed, permission denied, schema changed, invalid query, limit exceeded, timeout.
- Structured JSON logs with a request or run ID.
- Health checks for the application, PostgreSQL, Redis and workers. Metrics for run counts, duration and failures.
- Starting limits, all configurable: connect 10 s, preview 100 rows, run 10 minutes, 100,000 rows, 100 MB.

### 7.12 Stored data

Connection, schema version, selection, saved query, pipeline, run, result batch, audit event.

### 7.13 Web screens

Layouts for steps 1 and 2 were delegated by the product owner and built on 2026-11-30:

| Screen | Layout |
|---|---|
| Login | Product summary and connection path on the left, form on the right |
| Frame | Navigation rail (Dashboard, Connections, Audit log), top bar, page heading with its main action |
| Dashboard (first page after login) | Read only; connections are added and changed on the Connections screen. Four counts, connections needing attention, recent activity, service health |
| Connections | Search, table with status and row actions (test, edit, enable or disable) |
| Add and edit connection | Side panel: connection path showing where a test stops, then General, Server, Login and Security |
| Audit log | Paged table |

Screens still to be designed: schema browser and selection, query builder with preview, pipeline list and editor, run history, run detail and results.

Rules **(proposed)**:
- Desktop only, designed for widths of 1280 px and above. No mobile layouts.
- HTMX updates parts of a page; custom JavaScript only where HTMX is not enough.
- Bootstrap, Line Awesome and HTMX files are served by the application, not a public CDN.
- Forms are protected against CSRF, templates escape all output, and password fields are never pre-filled.
- Every screen and action passes the permission check in 7.10.

### 7.14 Reusable UI components

Decided:
- Base templates are reusable, including tables, offcanvas panels and tiles.
- Data is injected into them.
- Every component has its own CSS file. There is no single combined stylesheet.

Proposed:
- Components: page layout, sidebar, top bar, table, pagination, offcanvas, tile, modal, form fields, toast, empty state. They are shared by all modules and belong to none.
- Each component has one folder holding its Jinja2 template or macro, its CSS file, and its JavaScript file if it needs one.
- A component receives typed data (for example column definitions, rows and actions) and never queries services or the database itself.
- Module pages only assemble components and supply data. They do not copy component markup.
- CSS class names are scoped by component. Shared colours and spacing are CSS variables in their own file.
- The base layout links each component's CSS file, so fragments loaded by HTMX are already styled.

### 7.15 Engineering principles

Decided: follow DRY and SOLID.

How this applies here **(proposed)**:

| Principle | Application |
|---|---|
| DRY | One definition each for UI components, errors, permission checks and audit recording |
| Single responsibility | Route handlers handle web requests, services hold rules, repositories hold data access |
| Open/closed | A new database engine is a new adapter, with no change to callers |
| Liskov substitution | Every adapter passes the same test suite |
| Interface segregation | Consumers get only the small public interface, not admin operations |
| Dependency inversion | Services depend on interfaces for adapters, encryption, cache and jobs, supplied by injection |

### 7.16 Docker deployment

Decided: Docker application, all services in Docker with volumes; empty seeder; admin login in the environment file.

Proposed:

| Container | Purpose | Volume |
|---|---|---|
| `web` | Litestar application and screens | none |
| `worker` | Celery pipeline jobs | none |
| `postgres` | The service's own database | database data |
| `redis` | Job queue and compiled SQL cache | queue data |
| `migrate` | Applies database migrations, then exits | none |
| `seeder` | Runs after migrations, then exits. Empty for now, and safe to run repeatedly | none |

- Docker Compose starts everything, with health checks and startup ordering.
- Logs go to container output. Application containers run as a non-root user.
- Only the web port is published. PostgreSQL and Redis stay on the internal network.
- `.env` holds the admin login, encryption key and service passwords. It is never committed or built into an image; `.env.example` lists the names.
- The encryption key must be backed up separately: without it, stored connection passwords cannot be recovered.
- Database drivers, including the SQL Server ODBC driver, are installed in the images.

Settings, logging, audit, login and web setup shared by all services live in `shared/service_kit` (2026-11-30).

## 8. Testing (proposed)

- Unit tests for encryption, query compilation, schema comparison, type conversion and permissions.
- One shared adapter test suite run against real database containers for every engine.
- Security tests: no password in logs or responses, injection attempts through names and filter values, write attempts rejected.
- End-to-end test: add connection, select, build query, run pipeline, read results.

## 9. Delivery order (proposed)

1. Docker Compose setup, service skeleton, migrations, empty seeder, admin login, base UI components, errors, logging, permission check, audit. Each later step includes its screens.
2. Connections and encryption, PostgreSQL adapter.
3. Schema catalog and selection.
4. Query builder.
5. Pipelines and public interface.
6. MySQL/MariaDB, SQL Server and Oracle adapters.

## 10. Not covered here

- **Mobile and tablet use.**
- **Sending data to AI.** Rules for candidate data leaving the system belong to the Resume Builder design.

## 11. Left to the builder

Package layout, table columns and indexes, API paths and payload shapes, library versions, and how results are split into batches.
