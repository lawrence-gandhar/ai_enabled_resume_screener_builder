# Stage 2: Documents Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Admin uploads PDFs, presses Vectorize, and links documents to requirements in a new Interview Management module; every database text column becomes `TEXT`.

**Architecture:** A new module `interview_management` with its own tables, jobs and pages, built from shared code (`service_kit`, `ai_kit`, `ui_kit`). It reads requirements through a small interface in the module contract that Resume Builder implements.

**Tech Stack:** Python 3.12, Litestar, HTMX, SQLAlchemy, Alembic, pgvector, Celery, Ollama, pytest.

**Spec:** [docs/interview_management/design.md](../design.md), stage 2.

## Global Constraints

- Database string columns are `Text`, never `String(n)`, including IDs and foreign keys (owner's rule, 2026-12-01).
- Modules never import each other; a module imports from `app` only `app.module` and itself.
- A module owns its tables. `document_requirement.requirement_id` has no foreign key.
- Uploading only stores a file. The model runs only when the Admin presses a Vectorize button.
- Text PDFs only; `MAX_UPLOAD_MB` and `MAX_PAGES` apply; 20 files per upload; an identical file is rejected.
- States shown: Not vectorized, Queued, Processing, Ready, Failed with reason.
- Each UI component keeps its own CSS file; pages inject data into shared components. Desktop only.
- New job kind: `vectorize`. Existing kinds `ingest`, `rate`, `cv` and task name `jobs.run` are unchanged.
- Admin actions go to the audit log.
- Activate the environment first: `. .venv/bin/activate`. Baseline: ui_kit 50 passed; ai_kit 29 passed, 1 skipped; application 308 passed, 7 skipped.

## Review Focus

1. A document deleted while its job runs leaves no vectors and no failure. (Task 4)
2. After the embedding model changes, Ready documents are offered for vectorizing again. (Task 4)
3. Saving links on a searched or second page keeps the links that were not shown. (Task 6)
4. A requirement deleted in Resume Builder disappears from interview pages without an error. (Task 6)
5. Ollama unreachable shows Failed with the reason, and the document can be vectorized again. (Task 4)

## File Structure

| Path | Responsibility |
|---|---|
| `shared/service_kit/service_kit/{columns,repository,paging}.py` | Column helpers, generic data access, long lists (moved from Resume Builder) |
| `shared/ai_kit/ai_kit/vectors.py` | Vector store for any chunk table |
| `application/app/modules/interview_management/` | `__init__.py` (build), `settings.py`, `permissions.py`, `models.py`, `container.py` |
| `.../interview_management/documents/` | `service.py`, `vectorize.py`, `links.py` |
| `.../interview_management/{web,presenters,templates}/` | `documents.py` and `requirements.py` handlers, their data and pages |
| `application/migrations/versions/0007_text_columns.py`, `0008_documents.py` | Schema |

---

### Task 1: Every string column is `TEXT`

**Files:**
- Create: `application/migrations/versions/0007_text_columns.py`
- Modify: every model that uses `String` (`grep -rn "String(" application/app shared`), `shared/service_kit/service_kit/audit/service.py`, `resume_builder/people/{kinds,profile,resolver}.py`, `resume_builder/resumes/ingest.py`, `shared/ai_kit/ai_kit/files.py`, `docs/interview_management/design.md`, `README.md`
- Test: `application/tests/test_text_columns.py`; update the two trimming tests

**Interfaces (produces):** migration revision `"0007"`; all existing tables hold `TEXT`.

- [ ] **Step 1: Write the failing tests**

```python
# application/tests/test_text_columns.py
from sqlalchemy import String, Text, inspect
from service_kit.db import Base

from app.modules.data_management.connections import models as connection_models  # noqa: F401
from app.modules.resume_builder import models as resume_models  # noqa: F401
from tests.resume_builder.test_migrations import add_resume, database, migrate  # noqa: F401


def test_no_model_column_has_a_length_limit():
    limited = [f"{t.name}.{c.name}" for t in Base.metadata.tables.values() for c in t.columns
               if isinstance(c.type, String) and not isinstance(c.type, Text)]
    assert limited == []


def test_no_migrated_column_has_a_length_limit_and_data_survives(database):
    migrate("0006")
    with database.begin() as connection:
        add_resume(connection, 1, "Asha", "a@x.com")
    migrate("head")
    found = inspect(database)
    limited = [f"{t}.{c['name']}" for t in found.get_table_names() if t != "alembic_version"
               for c in found.get_columns(t) if getattr(c["type"], "length", None)]
    assert limited == []
    with database.connect() as connection:
        assert connection.exec_driver_sql("SELECT candidate_name FROM resume").scalar_one() == "Asha"
    migrate("0006", down=True)
    with database.connect() as connection:
        assert connection.exec_driver_sql("SELECT count(*) FROM resume").scalar_one() == 1
```

Replace `test_overlong_values_are_trimmed_to_column_size` with `test_long_values_are_kept_whole` (`len(saved[0].actor) == 500`), and `test_overlong_values_are_cut_to_fit` with `test_long_values_are_kept_whole` (`job.title == title.strip()`).

- [ ] **Step 2: Run** `(cd application && pytest -q tests/test_text_columns.py)` — Expected: both fail listing limited columns.
- [ ] **Step 3: Implement.** Models use `Text`. The migration lists every `(table, column, old length, nullable)` and alters each inside `op.batch_alter_table(table)`; downgrade restores the old lengths. Remove trimming that existed only to fit columns: `AuditService._fit`, the length slice in `Kind.fit` and `ProfileBuilder._details`, `[:150]`/`[:200]` on names and files in `resolver.py`, `ingest.py` and `clean_filename`. Keep `KEY_LENGTH` and the `[:200]` on email addresses in `resolver.py` and `profile.py`: unique indexes cannot hold unlimited text; say so in a comment. Keep form checks.
- [ ] **Step 4: Documents.** Add to the design's "Rules for data": "Database text columns are `TEXT` with no length limit." README "Back up and upgrade": the upgrade converts text columns and keeps data.
- [ ] **Step 5: Run** `(cd application && pytest -q)` and `(cd shared/ai_kit && pytest -q)` — Expected: all pass.
- [ ] **Step 6: Commit** — `refactor: store every string column as TEXT`

---

### Task 2: Shared pieces a second module needs

No behaviour change. **Files:**
- Move: `resume_builder/columns.py` to `service_kit/columns.py`; `resume_builder/paging.py` to `service_kit/paging.py`
- Create: `service_kit/repository.py`, `service_kit/templates/messages.html` (moved), `ai_kit/vectors.py`
- Modify: `resume_builder/{repository,models,container}.py`, `resume_builder/resumes/{vectors,service,ingest}.py` (delete `vectors.py`), `resume_builder/web/*.py`, `service_kit/web.py`, `ai_kit/files.py`, `app/main.py`, `app/installed.py`, importers
- Test: `shared/ai_kit/tests/test_files.py`

**Interfaces (produces):**
- `service_kit.columns`: `now`, `new_id`, `primary_id`, `owner(table)`, `created`, `updated`.
- `service_kit.repository.Repository(sessions)`: `get`, `find`, `add`, `change`, `remove`, as today. Resume Builder's `Repository` subclasses it and keeps `delete_resume`, `delete_requirement`.
- `service_kit.paging`: `PAGE_SIZE`, `window`, `link`, `paged`.
- `service_kit.web`: `FormData`, `actor(request) -> str`, `redirect(url) -> Response`, `refused(request, text) -> Template`.
- `ai_kit.vectors.VectorStore` protocol (`replace(owner_id, model, chunks, vectors)`, `delete(owner_id)`) and `SqlVectorStore(sessions, table: type, owner: str)`.
- `ai_kit.files.MAX_FILES = 20`; `check_pdf(data: bytes, max_mb: int) -> None` raising `Rejected("too_large")` or `Rejected("not_pdf")`.

- [ ] **Step 1: Write the failing test**

```python
# add to shared/ai_kit/tests/test_files.py
from ai_kit.errors import Rejected


@pytest.mark.parametrize(("data", "code"), [(b"%PDF-" + b"x" * 1024 * 1024, "too_large"), (b"hello", "not_pdf")])
def test_only_pdfs_within_the_size_limit_pass(data, code):
    with pytest.raises(Rejected) as error:
        check_pdf(data, max_mb=1)
    assert error.value.code == code
```

- [ ] **Step 2: Run** `(cd shared/ai_kit && pytest -q tests/test_files.py)` — Expected: import error for `check_pdf`.
- [ ] **Step 3: Move and repoint**; update `test_pgvector.py` to `SqlVectorStore(sessions, ResumeChunk, "resume_id")`; `main.py` uses `MAX_FILES`.
- [ ] **Step 4: Run** all three test suites — Expected: all pass.
- [ ] **Step 5: Commit** — `refactor: share data access, paging, web helpers and the vector store`

---

### Task 3: Requirement directory

**Files:** Modify `app/module.py`, `resume_builder/__init__.py`; create `resume_builder/requirements/directory.py`; test `application/tests/resume_builder/test_directory.py`.

**Interfaces (produces):** in `app.module`:
- `@dataclass(frozen=True) RequirementInfo(id: str, title: str, description: str, must_have: tuple[str, ...], nice_to_have: tuple[str, ...], pass_score: int)`
- `RequirementDirectory(Protocol)`: `async list() -> list[RequirementInfo]` (newest first), `async find(requirement_id: str) -> RequirementInfo | None`
- `Module.requirements: RequirementDirectory | None = None`, set by Resume Builder.

- [ ] **Step 1: Write the failing test** (uses the `run`/`world` fixtures and `requirement_form` from `test_services`):

```python
def test_other_modules_read_requirements_through_the_directory(run):
    async def scenario(s):
        made = await s.requirements.create("admin", requirement_form())
        directory = Directory(s.repository)
        listed, one = await directory.list(), await directory.find(made.id)
        await s.requirements.delete("admin", made.id)
        return made, listed, one, await directory.find(made.id)

    made, listed, one, gone = run(scenario)
    assert listed == [one] and gone is None
    assert (one.id, one.title, one.pass_score) == (made.id, made.title, made.pass_score)
    assert one.must_have == tuple(made.must_have)
```

- [ ] **Step 2: Run it** — Expected: import error for `Directory`.
- [ ] **Step 3: Implement** `Directory(repository)` and the contract.
- [ ] **Step 4: Run** `(cd application && pytest -q)` — Expected: pass.
- [ ] **Step 5: Commit** — `feat: let other modules read requirements`

---

### Task 4: Documents and vectorizing (services)

**Files:** Create the module's `__init__.py`, `settings.py`, `models.py`, `container.py`, `documents/{service,vectorize}.py`, `errors.py`, `migrations/versions/0008_documents.py`; modify `app/{config,installed,main}.py`, `app/modules/__init__.py`, `migrations/env.py`, `tests/conftest.py` (`interview_files_dir`), `tests/test_application.py` (independence pairs include the new module), `tests/test_jobs.py` (kinds now include `vectorize`); test `tests/interview_management/{conftest,test_documents}.py`.

**Interfaces:**
- Consumes: Tasks 2 and 3.
- Tables: `interview_document(id, filename, sha256 unique, size, status="new", error_code, page_count, vector_model, created_at, updated_at)`; `document_chunk(id, document_id owner, position, content, model, embedding Vector(768))`; `document_requirement(id, document_id owner, requirement_id, unique(document_id, requirement_id))`.
- `InterviewSettings(AISettings)`: `interview_files_dir: str = "/data/interview"`, property `interview_files_path`.
- `DocumentService`: `list()`, `get(id)` (404 "That document no longer exists"), `upload(actor, filename, data) -> Document`, `vectorize(actor, ids) -> int`, `delete(actor, id) -> Document`, `needs_vectors(document) -> bool` (not busy, and either not `ready` or `vector_model` differs from the embedder's).
- `VectorizeJob.run(document_id)`.
- `Services(documents, vectorize, repository, audit)` with property `jobs = {"vectorize": ...}` and `async run_job`.
- `interview_management.build(settings, resources, *, requirements, queue, embedder=None, vectors=None) -> Module`; module state key `interviews`. `build_modules` and `create_app` gain `document_vectors`.
- `errors.message(code)`: shared messages, with `duplicate`: "This file is already uploaded. Link the existing document to the requirement instead."
- Audit names: `document.upload` "Uploaded document", `document.vectorize` "Vectorized document", `document.delete` "Deleted document", `document.link` "Changed document links".

- [ ] **Step 1: Write the failing tests** in `test_documents.py`, with a `World` fixture like Resume Builder's:
  - `test_uploading_stores_only`: status `new`, file exists, `queue.jobs == []`, no vectors.
  - `test_the_same_file_is_refused`: second upload raises `Rejected` code `duplicate`.
  - `test_vectorizing_reads_splits_and_stores`: `vectorize` returns 1; after the job: `ready`, `page_count == 1`, `vector_model == "fake-embed"`, vectors stored; a second `vectorize` returns 0.
  - `test_a_scanned_file_fails_with_a_reason`: `blank_pdf()` gives `failed`, `no_text`.
  - `test_an_unreachable_model_fails_and_can_be_retried` (focus 5): `embedder.failure = "model_unreachable"`, then cleared; `vectorize` returns 1 and ends `ready`.
  - `test_a_changed_embedding_model_offers_ready_files_again` (focus 2): set `embedder.model = "other"`; `needs_vectors` true; `vectorize` returns 1.
  - `test_deleting_during_the_job_leaves_nothing` (focus 1): the embedder deletes the document inside `embed_documents`; afterwards no row, no vectors, no exception.
  - `test_delete_removes_file_vectors_and_links`.
- [ ] **Step 2: Run** `(cd application && pytest -q tests/interview_management)` — Expected: import errors.
- [ ] **Step 3: Implement.** Follow `resumes/service.py` and `resumes/ingest.py`; use `guarded`, `submit`, `is_busy`, `check_pdf`, `extract_text`, `split`, `SqlVectorStore(sessions, DocumentChunk, "document_id")`. The job re-reads the document before writing vectors and returns if it is gone. `delete` removes links and vectors explicitly (SQLite tests do not cascade). Add the audit name map in `build`.
- [ ] **Step 4: Add to `test_migrations.py`:** the table comparison imports the new models too.
- [ ] **Step 5: Run** `(cd application && pytest -q)` — Expected: pass.
- [ ] **Step 6: Commit** — `feat: store and vectorize interview documents`

---

### Task 5: Documents page and deployment

**Files:** Create `permissions.py`, `web/documents.py`, `presenters/documents.py`, `templates/{documents,documents_region}.html`; modify the module's `__init__.py`, `Dockerfile`, `compose.yaml`, `README.md`, `docs/architecture.md`; test `tests/interview_management/test_web.py`, `tests/test_application.py`.

**Interfaces:**
- `Permission.MANAGE_DOCUMENTS`.
- Routes under `/interview/documents`: `GET /` (`q`, `page`), `GET /table`, `POST /` (field `files`), `POST /vectorize` (`ids` or `all`), `POST /{id}/delete`.
- Navigation: ("Documents", "/interview/documents", "la-file-pdf"), group "Interview Management".
- Dashboard tiles: Documents, Vectorized, Failed.
- Page: header "Documents"; `file_upload`; card "Not vectorized" with a `pick_list` ("Vectorize selected", "Vectorize all"); table of all documents (File, Status, Uploaded, actions Delete) with search and pagination; refreshes every 3s while a job is busy.

- [ ] **Step 1: Write the failing tests:** upload then see the file and "Not vectorized"; `Vectorize all` queues one job per pending file and, after running them, shows "Ready"; no files and more than 20 files show the messages used by People; a non-PDF names the file and the reason; delete removes it; every route redirects to `/login` when signed out; a post without the CSRF token is refused; `/interview/documents` and the "Interview Management" heading join `test_one_sign_in_and_one_menu_reach_every_module`.
- [ ] **Step 2: Run** — Expected: 404s.
- [ ] **Step 3: Implement**, following `web/people.py`, `presenters/people.py` and `people_region.html`.
- [ ] **Step 4: Deployment.** `Dockerfile` creates and owns `/data/interview`; `compose.yaml` mounts volume `interview_files` there in `web` and `worker`.
- [ ] **Step 5: README:** module table row, a short "Interview Management" section (upload, Vectorize, limits, privacy: document text goes to your Ollama address), backup command `docker compose cp web:/data/interview ../interview-files-backup`.
- [ ] **Step 6: Run** all suites — Expected: pass.
- [ ] **Step 7: Commit** — `feat: upload and vectorize documents from the admin pages`

---

### Task 6: Linking documents and requirements

**Files:** Create `documents/links.py`, `web/requirements.py`, `presenters/requirements.py`, `templates/{choose,requirements}.html`; modify `ui_kit/models.py`, `components/pick_list/pick_list.html`, the module's container, `__init__.py`, documents presenter, `README.md`; tests `shared/ui_kit/tests/test_components.py`, `tests/interview_management/{test_links,test_web}.py`.

**Interfaces:**
- `PickRow.checked: bool = False`; `PickList.hidden: Sequence[tuple[str, str]] = ()` rendered as hidden inputs. An empty selection posts no `ids`.
- `LinkService(repository, requirements: RequirementDirectory, audit)`: `by_document() -> dict[str, list[RequirementInfo]]`, `by_requirement() -> dict[str, set[str]]` (document IDs; deleted requirements left out), `set_for_document(actor, document_id, shown: list[str], chosen: list[str])`, `set_for_requirement(actor, requirement_id, shown, chosen)` (404 "That requirement no longer exists"). Only IDs in `shown` change; unknown IDs are ignored; one audit entry per save that changes something.
- Routes: `GET|POST /interview/documents/{id}/requirements`; `GET /interview/requirements`, `GET /interview/requirements/{id}`, `POST /interview/requirements/{id}/documents`. Posts send `shown` and `ids`, then redirect with notice "Links saved."
- Navigation: ("Interviews", "/interview/requirements", "la-clipboard-check"). Documents table gains a "Requirements" badge column and the action "Choose requirements". The Interviews list shows Requirement, Documents, Ready.

- [ ] **Step 1: Write the failing tests**
  - `ui_kit`: a checked row renders `checked`; hidden pairs render as `<input type="hidden" name="shown" value="a">`.
  - `test_one_document_serves_many_requirements_and_the_reverse`.
  - `test_saving_changes_only_what_was_shown` (focus 3): linked to A and B; save `shown=[A]`, `chosen=[]`; B stays.
  - `test_unknown_ids_are_ignored`.
  - `test_a_deleted_requirement_disappears` (focus 4): service results omit it; `GET /interview/documents` and `/interview/requirements` return 200; its page returns 404.
  - Web: tick on a document page, see the badge; untick on the requirement page, badge gone; search keeps other links.
- [ ] **Step 2: Run** — Expected: failures for missing names and routes.
- [ ] **Step 3: Implement**, following `choose.html` and `service_kit.paging`.
- [ ] **Step 4: README:** how to link from either side.
- [ ] **Step 5: Run** all suites — Expected: pass.
- [ ] **Step 6: Commit** — `feat: link interview documents to requirements`

---

### Task 7: Verify on PostgreSQL and in Docker

**Files:** Create `application/tests/interview_management/test_pgvector.py` (same skip rule as Resume Builder's): the store replaces and deletes `document_chunk` rows, and deleting a document row cascades.

- [ ] **Step 1:** Run the README "Test" block with a throwaway `pgvector/pgvector:pg16` container on port 55432: `alembic upgrade 0006`, insert one row, `alembic upgrade head`, `pytest` — Expected: all pass, the row survives, `information_schema.columns` lists no `character varying`. Stop the container.
- [ ] **Step 2:** All three suites — Expected: pass.
- [ ] **Step 3:** `docker compose build`, then `docker compose run --rm --no-deps web python -c "import app.main, app.installed"` — Expected: exit 0.
- [ ] **Step 4:** `docker compose up -d` runs the migration on the owner's database. Back up first (README) and ask the owner before running it.
- [ ] **Step 5: Commit** — `test: cover document vectors on PostgreSQL`
