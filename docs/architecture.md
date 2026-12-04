# Architecture

Decided 2026-11-30: one system, one web application, divided into modules. This replaces the earlier "separate services" approach.

```
Admin ───────→ web (one sign-in, menu, dashboard, audit)
             ├── module: Settings (gateway, limits, portal address) ──→ database
             ├── module: Data Management
             ├── module: Resume Builder ──jobs──→ worker ──→ AI gateway
             ├── module: Interview Management ──jobs──→ worker
             ├── module: Staff Learning ──ExamGateway──→ Interview Management's attempts
             └── module: Academy (staff-made courses; menu, resources, courses, catalog, enrolment, progress, ratings and Admin oversight)
Test takers ─→ portal (participant sign-in, their own tests only)
           PostgreSQL with pgvector, Redis, uploaded files
```

## Module rules

- A module lives in `application/app/modules/<name>/` and is added through its `build` function, which returns the contract in `application/app/module.py`: menu links, pages, audit names and its dashboard section.
- A module declares the background jobs it runs in the same contract. Job kinds are unique across modules.
- The portal is the same code started by `application/app/portal.py`. A module gives it pages and its sign-in as a `PortalPart`. It gets no Admin password, no encryption key and no uploaded files, and its Docker network holds only the database and Redis. It shares the database superuser and Redis password, so a break-in there still reaches all stored data, sessions and the job queue.
- A test attempt copies its questions when it starts; the server holds its deadline and marks it. The portal's pages are given no correct answers.
- A module never imports another module. A test enforces this.
- A module owns its tables. If one module needs another's data, it goes through an interface defined for that purpose.
- Staff Learning (staff sign in here, with their own menu) reads attempts, documents and staff through `ExamGateway`, and requirements through `RequirementDirectory`, both in `application/app/module.py`; Interview Management implements the gateway. It owns the domain and staff-visible-document tables.
- Academy gives staff their own dropdown menu, owns its pages, the resources (PDF files and links) staff add, the courses and lessons they publish, the enrolments and lesson progress of their learners, and their ratings and comments, and gives the Admin an overview of courses and learners; it imports no other module. Staff Learning's person page reads a person's courses through `LearningReport` in `application/app/module.py`, which `installed.py` builds from the Academy and passes in.
- Interview Management reads Resume Builder's requirements through `RequirementDirectory` in `application/app/module.py`. Its tables refer to a requirement by ID only, without a foreign key.
- Shared behaviour lives in `shared/service_kit`; shared screens and components in `shared/ui_kit`.
- The Settings module owns the gateway address, API keys, models, limits and portal link address, in a draft and numbered snapshots. It is built first and gives the other modules a read-only `LiveSettings` (in `application/app/module.py`). The web app reads the latest snapshot revision on each request and the worker once per job, so a Reload reaches both without a restart; with no snapshot, the `.env` values apply. API keys are sealed with the cipher, which now lives in `shared/service_kit` (`service_kit.crypto`) and is shared with Data Management. The portal reads no settings.
- Model client, PDF reading, text vectors, file storage and background jobs live in `shared/ai_kit`, which never imports the application.
- `shared/ai_kit/ai_kit/graph/` is the batch kit: failure codes, the retry policy, per-item outcomes, a failure-proof step wrapper, fan-out, the pause gate, the Postgres checkpointer and `BatchRunner`. It knows nothing about resumes; a module supplies its graph and its steps. Resume Builder uses it to analyze and rate CVs in parallel.

## Trade-off

One deployment is simpler to run and change. A crash or release affects every module.
