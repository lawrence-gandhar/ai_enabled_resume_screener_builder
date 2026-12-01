# Stage 1: Shared Foundations Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Move the model client, PDF reading, text splitting, file storage and background jobs out of Resume Builder so Interview Management can use them, with no change in behaviour.

**Architecture:** A third shared package, `shared/ai_kit`, holds the moved code; Resume Builder imports it. Each module declares its job handlers in the `Module` contract, and the worker dispatches to whichever module owns the job kind.

**Tech Stack:** Python 3.12, Litestar, SQLAlchemy, Celery, Ollama over httpx, pypdf, pytest.

**Spec:** [docs/interview_management/design.md](../design.md), stage 1.

## Global Constraints

- No behaviour change: same screens, messages, settings names, defaults and database schema. No migration in this stage.
- Celery task name stays `jobs.run`; job kinds stay `ingest`, `rate`, `cv`.
- `shared/ai_kit` imports nothing from `app`. Modules still never import each other.
- Move files with `git mv` so history follows. Delete the old paths; no re-export shims.
- Follow the repository's style: short module docstrings, 120-column lines.
- Activate the environment first: `. .venv/bin/activate`.
- Baseline before this stage: `shared/ui_kit` 50 passed; `application` 317 passed, 8 skipped.

## Review Focus

1. A job queued before the upgrade and delivered after it still runs (task name and kinds unchanged). Pinned in Task 4.
2. A job kind no module owns (a stale message) is logged and dropped; the worker keeps running. Pinned in Task 4.
3. Two modules claiming the same job kind stops start-up instead of one silently winning. Pinned in Task 4.
4. A failed job still shows the same message on its row, including the CV-only "nothing read" message. Pinned in Task 1.
5. The Docker image contains `ai_kit`, so `web` and `worker` start. Checked in Task 5.

## File Structure

| New | Moved from (under `application/app/modules/resume_builder/`) |
|---|---|
| `shared/ai_kit/ai_kit/errors.py` | shared part of `errors.py` |
| `shared/ai_kit/ai_kit/settings.py` | model and upload fields of `settings.py` |
| `shared/ai_kit/ai_kit/llm/{__init__,base,ollama}.py` | `llm/`, plus `ollama_client` from `container.py` |
| `shared/ai_kit/ai_kit/{pdf,chunking,files}.py` | `resumes/` (and `clean_filename` from `resumes/service.py`) |
| `shared/ai_kit/ai_kit/jobs.py` | `jobs.py` |
| `application/app/installed.py` | module list from `app/main.py` |

`resumes/vectors.py` stays: it writes Resume Builder's own table.

---

### Task 1: The `ai_kit` package with errors, settings and model client

**Files:**
- Create: `shared/ai_kit/pyproject.toml`, `shared/ai_kit/ai_kit/__init__.py`, `ai_kit/errors.py`, `ai_kit/settings.py`
- Move: `resume_builder/llm/` to `shared/ai_kit/ai_kit/llm/`; `application/tests/resume_builder/test_ollama.py` to `shared/ai_kit/tests/test_ollama.py`
- Modify: `resume_builder/errors.py`, `resume_builder/settings.py`, `resume_builder/container.py`, every importer of `llm` and `Rejected` (find with `grep -rnE "llm\.(base|ollama)|\bRejected\b|ollama_client" application scripts`), `application/pyproject.toml`, `Dockerfile`, `README.md`, `docs/architecture.md`
- Test: `shared/ai_kit/tests/test_errors.py`, `shared/ai_kit/tests/test_independence.py`, `application/tests/resume_builder/test_errors.py`

**Interfaces (produces):**
- `ai_kit.errors.MESSAGES: dict[str, str]`: every current entry except `nothing_read`.
- `ai_kit.errors.message(code: str, extra: Mapping[str, str] | None = None) -> str`: looks in `extra`, then `MESSAGES`, else the `internal_error` text.
- `ai_kit.errors.Rejected(code: str = "invalid", errors: dict[str, str] | None = None)`, unchanged.
- `ai_kit.settings.AISettings(ServiceSettings)`: `ollama_url`, `ollama_chat_model`, `ollama_embed_model`, `ollama_timeout`, `ollama_context_size`, `max_upload_mb`, `max_pages`, with today's defaults and bounds.
- `ResumeBuilderSettings(AISettings)`: keeps `files_dir`, `files_path`, `text_limit`.
- `ai_kit.llm.base`: `EMBEDDING_SIZE`, `Reply`, `ModelError`, `Embedder`, `LanguageModel`, `ModelStatus`.
- `ai_kit.llm.ollama.OllamaClient` (unchanged) and `ollama_client(settings: AISettings) -> OllamaClient`.
- `app.modules.resume_builder.errors.message(code: str) -> str`: calls the shared one with its own `MESSAGES = {"nothing_read": <today's text>}`.

- [ ] **Step 1: Write the failing tests**

```python
# shared/ai_kit/tests/test_errors.py
from ai_kit.errors import MESSAGES, message


def test_extra_messages_come_first_then_shared_then_the_general_one():
    assert message("own", {"own": "Mine."}) == "Mine."
    assert message("not_pdf") == "This is not a PDF file."
    assert message("unheard_of") == MESSAGES["internal_error"]
```

```python
# application/tests/resume_builder/test_errors.py
from app.modules.resume_builder.errors import message


def test_resume_and_shared_messages_are_both_found():
    assert message("nothing_read").startswith("No details could be read from this CV.")
    assert message("model_timeout") == "Ollama took too long to answer."
```

```python
# shared/ai_kit/tests/test_independence.py
import ast
from pathlib import Path

PACKAGE = Path(__file__).parent.parent / "ai_kit"


def test_the_package_never_imports_the_application():
    for path in PACKAGE.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            names = [node.module or ""] if isinstance(node, ast.ImportFrom) else (
                [alias.name for alias in node.names] if isinstance(node, ast.Import) else [])
            assert not [n for n in names if n == "app" or n.startswith("app.")], path
```

- [ ] **Step 2: Run to see them fail**

Run: `(cd shared/ai_kit && pytest -q)` — Expected: `ModuleNotFoundError: No module named 'ai_kit'`.

- [ ] **Step 3: Create the package**

`pyproject.toml` follows `shared/service_kit/pyproject.toml`: name `ai-kit`; dependencies `service-kit`, `httpx>=0.27,<1`, `pydantic>=2.9,<3`, `pypdf>=5,<7`; optional `test = ["pytest>=8"]`; packages `ai_kit*`. In `application/pyproject.toml` replace `httpx` and `pypdf` with `ai-kit`. Add `/srv/shared/ai_kit` to the `pip install -e` line in `Dockerfile`, between `service_kit` and `application`.

- [ ] **Step 4: Move the code and repoint imports**

`git mv` the `llm` folder and `test_ollama.py`; add `errors.py`, `settings.py` and `ollama_client` as in Interfaces; update every importer found by the grep.

- [ ] **Step 5: Update the documents**

README "Test": `pip install -e shared/ui_kit -e shared/service_kit -e "shared/ai_kit[test]" -e "application[test]"` and `(cd shared/ui_kit && pytest) && (cd shared/ai_kit && pytest) && (cd application && pytest)`. README "Layout" and `docs/architecture.md` "Module rules": add `shared/ai_kit/` — "Model client, PDF reading, file storage and background jobs".

- [ ] **Step 6: Install and run all tests**

Run: `pip install -q -e shared/ui_kit -e shared/service_kit -e "shared/ai_kit[test]" -e "application[test]" && (cd shared/ai_kit && pytest -q) && (cd application && pytest -q)`
Expected: all pass, no new skips beyond the live Ollama test, which moves to `ai_kit`.

- [ ] **Step 7: Commit** — `git add -A shared application scripts Dockerfile README.md docs && git commit -m "refactor: move the model client and shared errors into ai_kit"`

---

### Task 2: PDF reading, text splitting and file storage

**Files:**
- Move: `resume_builder/resumes/{pdf,chunking,files}.py` to `shared/ai_kit/ai_kit/`
- Modify: `resume_builder/resumes/{ingest,service}.py`, `matching/rate_job.py`, `people/extractor.py`, `container.py`, `scripts/check_extraction.py`
- Test: Create `shared/ai_kit/tests/test_chunking.py` (move the two `split` tests out of `application/tests/resume_builder/test_text_rules.py`) and `shared/ai_kit/tests/test_files.py`

**Interfaces:**
- Consumes: `ai_kit.errors.Rejected`.
- Produces: `ai_kit.pdf.extract_text(data: bytes, max_pages: int) -> tuple[str, int]`; `ai_kit.chunking.split(text: str, size: int = 900, overlap: int = 150) -> list[str]`; `ai_kit.files.FileStore(folder: Path)` with `save(item_id: str, data: bytes) -> None`, `read(item_id) -> bytes`, `delete(item_id) -> None`; `ai_kit.files.clean_filename(name: str, default: str = "document.pdf") -> str`. `ResumeService` passes `default="resume.pdf"`.

- [ ] **Step 1: Write the failing test**

```python
# shared/ai_kit/tests/test_files.py
import pytest

from ai_kit.files import FileStore, clean_filename


def test_a_file_is_kept_under_its_id_until_deleted(tmp_path):
    store = FileStore(tmp_path / "new")
    store.save("abc", b"data")
    assert store.read("abc") == b"data" and (tmp_path / "new" / "abc.pdf").exists()
    store.delete("abc")
    store.delete("abc")
    assert not (tmp_path / "new" / "abc.pdf").exists()


@pytest.mark.parametrize(("name", "expected"), [
    ("../../etc/cv.pdf", "cv.pdf"), ("C:\\docs\\cv.pdf", "cv.pdf"), ("a\nb.pdf", "ab.pdf"), ("", "document.pdf")])
def test_names_are_made_safe(name, expected):
    assert clean_filename(name) == expected


def test_the_default_name_can_be_chosen():
    assert clean_filename("", default="resume.pdf") == "resume.pdf"
```

- [ ] **Step 2: Run to see it fail** — `(cd shared/ai_kit && pytest -q tests/test_files.py)`; Expected: import error for `ai_kit.files`.
- [ ] **Step 3: `git mv` the three files, add `clean_filename` to `files.py`, move the two chunking tests, repoint imports.**
- [ ] **Step 4: Run** `(cd shared/ai_kit && pytest -q) && (cd application && pytest -q)` — Expected: all pass.
- [ ] **Step 5: Commit** — `git add -A shared application scripts && git commit -m "refactor: move PDF reading, splitting and file storage into ai_kit"`

---

### Task 3: Background job rules

**Files:**
- Move: `resume_builder/jobs.py` to `shared/ai_kit/ai_kit/jobs.py`
- Modify: every importer (`grep -rn "resume_builder.jobs" application`), `shared/ai_kit/pyproject.toml` (no new dependency: Celery arrives through `service-kit`)
- Test: Create `shared/ai_kit/tests/test_jobs.py`

**Interfaces:**
- Consumes: `ai_kit.errors.Rejected`, `ai_kit.llm.base.ModelError`.
- Produces: `ai_kit.jobs` with `TASK_NAME = "jobs.run"`, `ACTIVE`, `STALE_AFTER`, `JobQueue`, `CeleryQueue(celery_app)`, `is_busy(row) -> bool`, `submit(queue, repository, row, kind)`, `guarded(repository, model, row_id, kind, work)`. A repository is anything with `async change(model, row_id, **values) -> bool`.

- [ ] **Step 1: Write the failing test**

```python
# shared/ai_kit/tests/test_jobs.py
import asyncio

import pytest

from ai_kit.errors import Rejected
from ai_kit.jobs import TASK_NAME, guarded
from ai_kit.llm.base import ModelError


class Rows:
    def __init__(self, exists=True):
        self.changes, self.exists = [], exists

    async def change(self, model, row_id, **values):
        self.changes.append(values)
        return self.exists


def raising(error):
    async def work():
        raise error
    return work


def test_the_task_name_does_not_change():
    assert TASK_NAME == "jobs.run"


@pytest.mark.parametrize(("error", "code"), [
    (Rejected("no_text"), "no_text"), (ModelError("model_timeout"), "model_timeout"),
    (RuntimeError("secret"), "internal_error")])
def test_a_failure_is_recorded_on_the_row(error, code):
    rows = Rows()
    asyncio.run(guarded(rows, object, "1", "ingest", raising(error)))
    assert rows.changes[-1] == {"status": "failed", "error_code": code}


def test_work_is_skipped_when_the_row_is_gone():
    rows = Rows(exists=False)
    asyncio.run(guarded(rows, object, "1", "ingest", raising(AssertionError("ran"))))
    assert len(rows.changes) == 1
```

- [ ] **Step 2: Run to see it fail** — `(cd shared/ai_kit && pytest -q tests/test_jobs.py)`; Expected: import error for `ai_kit.jobs`.
- [ ] **Step 3: `git mv` the file and repoint imports.**
- [ ] **Step 4: Run** `(cd shared/ai_kit && pytest -q) && (cd application && pytest -q)` — Expected: all pass.
- [ ] **Step 5: Commit** — `git add -A shared application && git commit -m "refactor: move background job rules into ai_kit"`

---

### Task 4: Modules own their job handlers

**Files:**
- Create: `application/app/installed.py`, `application/tests/test_jobs.py`
- Modify: `application/app/module.py`, `application/app/main.py`, `application/app/worker.py`, `resume_builder/__init__.py`, `resume_builder/container.py`, `docs/architecture.md`

**Interfaces:**
- Produces:
  - `app.module.JobHandler = Callable[[str], Awaitable[None]]`; `Module.jobs: dict[str, JobHandler] = field(default_factory=dict)`, the last field.
  - `Services.jobs` property returning `{"ingest": ..., "rate": ..., "cv": ...}`; `Services.run_job` uses it.
  - `app.installed.build_modules(settings, resources, *, queue: JobQueue, adapters=None, resolve: Resolver = system_resolver, embedder=None, model=None, vectors=None, model_status=None) -> list[Module]`: the only list of installed modules.
  - `app.installed.job_handlers(modules: list[Module]) -> dict[str, JobHandler]`: raises `ValueError` naming a kind claimed twice.
  - `app.installed.run_job(handlers, kind: str, item_id: str) -> None` (async): unknown kind logs an error with the kind and returns.

- [ ] **Step 1: Write the failing test**

```python
# application/tests/test_jobs.py
import asyncio
from types import SimpleNamespace

import pytest
from service_kit.app import build_resources

from app.config import load_settings
from app.installed import build_modules, job_handlers, run_job
from tests.resume_builder.fakes import RecordingQueue


def module(**jobs):
    return SimpleNamespace(jobs=jobs)


def test_every_existing_job_kind_is_still_handled(settings_values):
    async def kinds():
        settings = load_settings(**settings_values)
        resources = build_resources(settings)
        try:
            return set(job_handlers(build_modules(settings, resources, queue=RecordingQueue())))
        finally:
            await resources.close()

    assert asyncio.run(kinds()) == {"ingest", "rate", "cv"}


def test_two_modules_cannot_claim_one_kind():
    async def handler(_):
        pass

    with pytest.raises(ValueError, match="ingest"):
        job_handlers([module(ingest=handler), module(ingest=handler)])


def test_a_known_kind_runs_and_an_unknown_one_is_dropped(caplog):
    ran = []

    async def handler(item_id):
        ran.append(item_id)

    asyncio.run(run_job({"ingest": handler}, "ingest", "7"))
    asyncio.run(run_job({"ingest": handler}, "gone", "8"))
    assert ran == ["7"] and "Unknown job" in caplog.text
```

- [ ] **Step 2: Run to see it fail** — `(cd application && pytest -q tests/test_jobs.py)`; Expected: `No module named 'app.installed'`.
- [ ] **Step 3: Implement.** `main.create_app` calls `build_modules`. In `worker._run`, keep fresh resources per job, then `await run_job(job_handlers(build_modules(settings, resources, queue=CeleryQueue(celery_app))), kind, item_id)`. The worker no longer imports Resume Builder.
- [ ] **Step 4: Add to `docs/architecture.md` "Module rules":** a module declares the background jobs it runs in the same contract; job kinds are unique across modules.
- [ ] **Step 5: Run** `(cd application && pytest -q)` — Expected: all pass.
- [ ] **Step 6: Commit** — `git add -A application docs && git commit -m "refactor: let each module declare its background jobs"`

---

### Task 5: Verify the whole stage

**Files:** none unless a check fails.

- [ ] **Step 1:** `grep -rnE "resume_builder\.(llm|jobs)|resumes\.(pdf|chunking|files)" application scripts shared` — Expected: no output.
- [ ] **Step 2:** `(cd shared/ui_kit && pytest -q) && (cd shared/ai_kit && pytest -q) && (cd application && pytest -q)` — Expected: all pass.
- [ ] **Step 3:** `PYTHONPATH=application python -c "import sys; sys.argv=['x']; import runpy; runpy.run_path('scripts/check_extraction.py')"` — Expected: no import error.
- [ ] **Step 4:** `docker compose build && docker compose run --rm --no-deps web python -c "import ai_kit, app.main, app.installed"` — Expected: exit 0. If a `.env` is missing or Docker is unavailable, report the step as not run.
- [ ] **Step 5:** `docker compose up -d && docker compose ps` — Expected: `web` and `worker` healthy. This restarts a running installation, so ask the owner first.
