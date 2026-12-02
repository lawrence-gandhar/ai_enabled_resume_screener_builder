# Parallel Analysis and Compare Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Analyze and Rate run many CVs in parallel on LangGraph, with retry, pause, resume and a batch status, plus a Compare page, using a shared kit so no generic code is written twice.

**Architecture:** A generic batch kit in `shared/ai_kit/ai_kit/graph/` (failures, retry, outcomes, isolation, fan-out, pause gate, checkpointer, runner). Resume Builder supplies only its steps (the existing ingest and rate logic split into idempotent steps), a `BatchService`, and screens. State lives in LangGraph checkpoints (Postgres) and an `analysis_batch` row.

**Tech Stack:** Python 3.12, LangGraph 1.2.x, langgraph-checkpoint-postgres 3.2.x, Litestar, HTMX, SQLAlchemy, Celery, pytest.

**Spec:** `docs/resume_builder/design.md` ("Revision 4", approved 2026-12-02) and `docs/settings/design.md` ("Addition approved 2026-12-02").

## Global Constraints
- Python 3.12; new libraries only `langgraph` (1.2.x) and `langgraph-checkpoint-postgres` (3.2.x); no LangChain.
- Model calls only through `LanguageModel`, `Embedder`, `ModelError`; graph code imports no model client.
- Every new column is `Text` (or `Integer`, `JSON`, `DateTime`, `Boolean`); no `String(n)`; `tests/test_text_columns.py` must pass.
- Scores stay computed by `matching/scoring.py`; the Compare page never calls the model.
- Only a click starts the model (Analyze, Rate, Resume, Retry failed). Nothing restarts by itself.
- Logs carry `batch_id` and `resume_id` and never CV text or prompts.
- One CSS file per component; reuse `ui_kit` components (`job_progress`, `table`, `card`); no stylesheet shared across components.
- Defaults: `analysis_concurrency` 1 to 32, `.env` name `ANALYSIS_CONCURRENCY`, default 2; retry on `model_timeout`, `model_unreachable`, `model_rate_limited`, 3 tries; Compare takes 2 to 5 people; the Celery worker stays `--concurrency=1`.
- Work on a new branch from `main` following the repo `git-workflow` skill (linear history). Commit messages end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
- The README is updated before the work is called done (Task 12).

## Review Focus
- Analyze clicked twice on the same CVs: the second click starts no second batch and repeats no model work.
- A CV deleted while its batch runs: that CV is recorded `skipped`, nothing crashes, the others finish.
- The gateway is not set up (`model_not_configured`): every CV ends `failed` with that code, the batch ends `failed`, and nothing stays "processing".
- Pause clicked on a batch that already finished, or Resume on one that is not paused: no change and no error.
- `analysis_concurrency` changed in Settings while a batch runs: the running batch keeps its value; the next batch uses the new one.
- Compare with one person, six people, a duplicated id, a person with no rating for the requirement, or an id that does not exist: a clear message or a skipped column, never a crash.

---

## File Structure

| File | Responsibility |
|---|---|
| `shared/ai_kit/ai_kit/graph/failures.py` | error to code, transient test |
| `shared/ai_kit/ai_kit/graph/retry.py` | `TRANSIENT` retry policy |
| `shared/ai_kit/ai_kit/graph/outcome.py` | `Outcome`, `collect` reducer |
| `shared/ai_kit/ai_kit/graph/isolated.py` | failure-proof step wrapper |
| `shared/ai_kit/ai_kit/graph/fanout.py` | `dispatch`, `run_config` |
| `shared/ai_kit/ai_kit/graph/gate.py` | pause gate |
| `shared/ai_kit/ai_kit/graph/checkpoint.py` | open and set up the Postgres checkpointer |
| `shared/ai_kit/ai_kit/graph/runner.py` | `BatchStore` protocol, `BatchRunner` |
| `application/app/modules/resume_builder/batches/` | `models.py`, `repository.py`, `steps.py`, `graph.py`, `service.py` |
| `application/migrations/versions/0013_analysis_batch.py` | the batch table |
| `shared/ui_kit/ui_kit/components/batch_status/` | `batch_status.html`, `.css` |
| `application/app/modules/resume_builder/{compare presenter, template, route}` | Compare page |

---

### Task 1: Dependencies and a throwaway check of LangGraph behavior

**Files:**
- Modify: `shared/ai_kit/pyproject.toml` (dependencies)
- Create (not committed): `<scratchpad>/spike_langgraph.py`
- Create: `docs/resume_builder/plans/2026-12-02-spike-result.md`

**Interfaces:** Produces the decisions that Tasks 3, 4 and 7 follow.

- [ ] **Step 1:** Add `langgraph>=1.2,<2` and `langgraph-checkpoint-postgres>=3.2,<4` to `ai-kit` dependencies; install into the project venv (Python 3.12); run `python -c "import langgraph, langgraph.checkpoint.postgres"`. Expected: no error.
- [ ] **Step 2: Write the spike with a fake graph (no model) that answers six questions, each as an assert with printed result:**
  1. `config={"max_concurrency": 2}` with 6 `Send` workers: the most running at once is 2.
  2. A worker that returns a failed outcome through a list reducer: the closing node still runs and sees all 6 outcomes.
  3. A worker node with `retry_policy=RetryPolicy(max_attempts=3, retry_on=...)` that fails twice then succeeds: it succeeds. Then one that always fails: what happens to its siblings, and is the run resumable on the same `thread_id`?
  4. Same `thread_id` run again after an interruption (raise in one worker): finished workers do not run again.
  5. `interrupt()` in 3 parallel workers stops the run; one `Command(resume=...)` continues all three.
  6. The checkpointer works in `asyncio.run` with a fresh connection per run, as Celery jobs do (use the repo's test Postgres, `TEST_PGVECTOR_URL`).
- [ ] **Step 3: Run it.** Run: `python <scratchpad>/spike_langgraph.py`. Expected: each answer printed.
- [ ] **Step 4:** Write `2026-12-02-spike-result.md` with the six answers and these decisions: **retry** (use native `RetryPolicy` on the node if an exhausted policy leaves siblings finished and the run resumable; otherwise `isolated` retries inside the wrapper using `TRANSIENT`'s fields); **pause** (use `interrupt()` if check 5 holds; otherwise `gate` returns a `paused` outcome and Resume runs the batch again for the unfinished CVs, which is safe because every step is idempotent); **limit** (use `max_concurrency` if check 1 holds; otherwise a semaphore in `fanout.py`). **If a check fails and the fallback changes a public signature below, stop and report to the product owner before Task 2.**
- [ ] **Step 5: Commit** the dependency change and the result note.

### Task 2: `failures.py` and removal of the duplicate error mapping

**Files:**
- Create: `shared/ai_kit/ai_kit/graph/__init__.py`, `shared/ai_kit/ai_kit/graph/failures.py`
- Modify: `shared/ai_kit/ai_kit/jobs.py` (`guarded`), `application/app/modules/resume_builder/matching/rate_job.py:36-46`
- Test: `shared/ai_kit/tests/test_failures.py`; existing `shared/ai_kit/tests/test_jobs.py`, `application/tests/test_jobs.py`, `application/tests/resume_builder/test_ratings.py`

**Interfaces:**
- Produces: `TRANSIENT_CODES: frozenset[str]` = {`model_timeout`, `model_unreachable`, `model_rate_limited`}; `failure_code(error: BaseException) -> str`; `is_transient(error: BaseException) -> bool`.

- [ ] **Step 1: Write failing tests:** `test_failure_code_uses_the_code_of_rejected_and_model_error` (`Rejected("no_text")` gives `no_text`, `ModelError("model_timeout")` gives `model_timeout`); `test_failure_code_hides_other_errors` (`ValueError("secret resume text")` gives `internal_error` and the text appears in no log record); `test_is_transient_only_for_the_three_codes`.
- [ ] **Step 2:** Run `python -m pytest shared/ai_kit/tests/test_failures.py -q`. Expected: FAIL (module missing).
- [ ] **Step 3:** Implement the three names in `failures.py`; the unexpected-error branch logs only `type(error).__name__` with the same `context` shape `guarded` logs today.
- [ ] **Step 4:** Change `guarded` and `RateJob.run` to call `failure_code`; delete their own mapping. Behavior is unchanged.
- [ ] **Step 5:** Run `python -m pytest shared/ai_kit/tests application/tests/test_jobs.py application/tests/resume_builder -q`. Expected: PASS, same count as before plus the new tests.
- [ ] **Step 6: Commit.**

### Task 3: `outcome.py`, `retry.py`, `isolated.py`

**Files:**
- Create: `shared/ai_kit/ai_kit/graph/outcome.py`, `retry.py`, `isolated.py`
- Test: `shared/ai_kit/tests/test_graph_steps.py`

**Interfaces:**
- Consumes: `failure_code`, `is_transient`.
- Produces: `Outcome` (TypedDict: `item_id: str`, `status: Literal["done","failed","skipped"]`, `code: str`); `collect(left: list[Outcome], right: list[Outcome]) -> list[Outcome]` (merge by `item_id`, the newer wins, order kept); `TRANSIENT: RetryPolicy` (`max_attempts=3`, growing pause, `retry_on=is_transient`); `isolated(step: Callable[[dict], Awaitable[dict]], *, item_key: str) -> Callable[[dict], Awaitable[dict]]`: runs `step`; on a final failure returns `{"outcomes": [Outcome(failed, code)]}` and marks the state so later steps for that item do nothing; on success returns the step's own update.

- [ ] **Step 1: Write failing tests:** `test_collect_keeps_every_item_and_newer_wins` (two items, then a retry of one: two outcomes, the second replaced); `test_isolated_turns_a_lasting_failure_into_a_failed_outcome` (a step raising `ModelError("model_unauthorized")` returns a failed outcome with that code, no raise); `test_isolated_retries_a_transient_error_then_succeeds` (fails twice with `model_timeout`, passes on the third: `done`; a fake sleep records growing pauses); `test_isolated_gives_up_after_three_transient_failures` (failed, code `model_timeout`, exactly 3 calls); `test_isolated_skips_a_step_after_an_earlier_failure`.
- [ ] **Step 2:** Run the file. Expected: FAIL.
- [ ] **Step 3:** Implement per the retry decision in the spike note; the pause is injectable (`sleep` argument defaulting to `asyncio.sleep`) so tests do not wait.
- [ ] **Step 4:** Run the file. Expected: PASS.
- [ ] **Step 5: Commit.**

### Task 4: `fanout.py` and `gate.py`

**Files:**
- Create: `shared/ai_kit/ai_kit/graph/fanout.py`, `gate.py`
- Test: `shared/ai_kit/tests/test_graph_fanout.py`

**Interfaces:**
- Produces: `dispatch(worker: str, items: Sequence[dict]) -> list[Send]` (one `Send(worker, item)` per item, nothing shared between items); `run_config(thread_id: str, max_concurrency: int) -> RunnableConfig`; `gate(is_paused: Callable[[str], Awaitable[bool]], *, batch_key: str = "batch_id") -> Callable[[Step], Step]`: before the wrapped step runs, if `is_paused(state[batch_key])` is true, pauses the run as chosen in the spike note; otherwise runs the step.

- [ ] **Step 1: Write failing tests:** `test_dispatch_makes_one_send_per_item_with_only_that_item` (4 items give 4 `Send`, each `.arg` equals its item); `test_run_config_sets_thread_and_limit`; `test_gate_lets_an_unpaused_batch_through`; `test_gate_stops_a_paused_batch_and_a_resume_continues_it` (a two-node fake graph on an in-memory saver); `test_most_running_at_once_never_exceeds_the_limit` (6 workers, limit 2, a counter records the peak).
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement. Use the spike's finding for pause and for the limit.
- [ ] **Step 4:** Run. Expected: PASS.
- [ ] **Step 5: Commit.**

### Task 5: `checkpoint.py` and the migrate step

**Files:**
- Create: `shared/ai_kit/ai_kit/graph/checkpoint.py`, `application/app/checkpoints.py`
- Modify: `compose.yaml` (`migrate` command)
- Test: `shared/ai_kit/tests/test_checkpoint.py` (skipped without `TEST_PGVECTOR_URL`, like `test_pgvector.py`)

**Interfaces:**
- Produces: `plain_url(sqlalchemy_url: str) -> str` (turns `postgresql+psycopg://` into `postgresql://`); `open_checkpointer(database_url: str) -> AsyncContextManager[AsyncPostgresSaver]` (fresh connection for one job); `setup_checkpointer(database_url: str) -> None` (creates the library's tables once).

- [ ] **Step 1: Write failing tests:** `test_plain_url_drops_the_driver_name`; `test_setup_is_repeatable_and_a_checkpoint_round_trips` (Postgres: setup twice, save and read one checkpoint).
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement. `app/checkpoints.py` has `main()` reading the app settings' database URL and calling `setup_checkpointer`; `compose.yaml` `migrate` runs `sh -c "alembic upgrade head && python -m app.checkpoints"`. `tests/test_compose.py` must still pass; extend it to assert the command.
- [ ] **Step 4:** Run `python -m pytest shared/ai_kit/tests/test_checkpoint.py application/tests/test_compose.py -q`. Expected: PASS (Postgres test skipped without the variable; run it once with a test server).
- [ ] **Step 5: Commit.**

### Task 6: `analysis_batch` table and repository

**Files:**
- Create: `application/app/modules/resume_builder/batches/__init__.py`, `models.py`, `repository.py`, `application/migrations/versions/0013_analysis_batch.py`
- Modify: `application/app/modules/resume_builder/models.py` (register the new model like `rating_models`), `application/migrations/env.py` only if it lists models
- Test: `application/tests/resume_builder/test_batch_repository.py`; `application/tests/resume_builder/test_migrations.py`; `application/tests/test_text_columns.py`

**Interfaces:**
- Produces: model `AnalysisBatch` (`id`, `kind` `analyze|rate`, `requirement_ids` JSON, `resume_ids` JSON, `status` `pending|processing|paused|completed|partial|failed`, `paused` Boolean, `done` Integer, `failed` Integer, `created_at`, `updated_at`, `finished_at` nullable); `BatchRepository(sessions)` with `create(kind, resume_ids, requirement_ids) -> AnalysisBatch`, `get(batch_id) -> AnalysisBatch | None`, `change(batch_id, **values) -> bool`, `busy_resume_ids(resume_ids) -> set[str]` (those already in a `pending|processing|paused` batch), `latest(kind) -> AnalysisBatch | None`; the `BatchStore` protocol of Task 7 is satisfied by `get`, `change`.

- [ ] **Step 1: Write failing tests:** `test_create_and_read_a_batch`; `test_change_returns_false_for_a_missing_batch`; `test_busy_resume_ids_lists_only_cvs_in_unfinished_batches`; the migration test for `0013` (upgrade and downgrade); the text-column test must see no `String(n)`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement model, repository (extending `service_kit.repository.Repository` like the module's other repositories) and migration `0013` (`down_revision = "0012"`).
- [ ] **Step 4:** Run `python -m pytest application/tests/resume_builder/test_batch_repository.py application/tests/resume_builder/test_migrations.py application/tests/test_text_columns.py -q`. Expected: PASS.
- [ ] **Step 5: Commit.**

### Task 7: `runner.py` (generic `BatchRunner`)

**Files:**
- Create: `shared/ai_kit/ai_kit/graph/runner.py`
- Test: `shared/ai_kit/tests/test_graph_runner.py`

**Interfaces:**
- Consumes: `run_config`, `open_checkpointer`, `BatchStore` (`get(batch_id)`, `change(batch_id, **values)`).
- Produces: `BatchRunner(store: BatchStore, graph_factory: Callable[[BaseCheckpointSaver], CompiledGraph], concurrency: Callable[[], int], database_url: str)` with `async start(batch_id)`, `async pause(batch_id)`, `async resume(batch_id)`, `async retry_failed(batch_id)`. `start` and `resume` run the graph on `thread_id = batch_id`, then set the batch status from the outcomes (`completed` all done, `partial` some failed, `failed` all failed, `paused` if the run stopped at the gate) and the `done` and `failed` counts, and `finished_at`. `pause` sets `paused=True, status="paused"` only for an unfinished batch; `resume` clears it and does nothing for a batch not paused or already finished. `retry_failed` runs again only the items whose outcome is `failed`.

- [ ] **Step 1: Write failing tests** with a fake store and a fake graph on an in-memory saver: `test_start_marks_completed_when_all_items_pass`; `test_start_marks_partial_when_one_fails_and_counts_both`; `test_all_failed_marks_failed`; `test_pause_then_resume_finishes_the_batch`; `test_pause_on_a_finished_batch_changes_nothing`; `test_resume_on_a_batch_not_paused_changes_nothing`; `test_retry_failed_runs_only_the_failed_items`; `test_a_missing_batch_is_ignored`; `test_concurrency_is_read_at_start_and_not_during_the_run`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement. Any error escaping the graph sets the batch `failed` with the code from `failure_code` and is logged by type only.
- [ ] **Step 4:** Run. Expected: PASS.
- [ ] **Step 5: Commit.**

### Task 8: Resume Builder steps, graph, `BatchService`, job wiring

**Files:**
- Create: `application/app/modules/resume_builder/batches/steps.py`, `graph.py`, `service.py`
- Modify: `application/app/modules/resume_builder/resumes/ingest.py`, `matching/rate_job.py` (split into step functions; logic unchanged), `resumes/service.py` (`analyze`), `matching/ratings.py` (`choose`), `container.py` (`Services.batches`, `Services.jobs["batch"]`, keep `ingest`, `rate`, `cv`), `__init__.py` (audit names `batch.start`, `batch.pause`, `batch.resume`, `batch.retry`)
- Test: `application/tests/resume_builder/test_batch_steps.py`, `test_batch_graph.py`, `test_batch_service.py`; existing `test_services.py`, `test_ratings.py`

**Interfaces:**
- Consumes: Tasks 2 to 7.
- Produces: step functions `read_pdf(resume_id)`, `embed(resume_id)`, `extract(resume_id)`, `resolve_profile(resume_id)`, `rate(resume_id, requirement_ids)`; each loads its own CV, does nothing if its result is already stored, and returns a small state update. `build_graph(services, checkpointer) -> CompiledGraph` with nodes `validate`, `dispatch`, `cv_worker`, `close`; worker state `{batch_id, resume_id}` only; batch state `{batch_id, resume_ids, requirement_ids, outcomes}`. `BatchService(repository, runner, queue, audit, resumes, ratings)` with `start_analyze(actor, resume_ids) -> tuple[AnalysisBatch | None, int]`, `start_rate(actor, pairs) -> tuple[AnalysisBatch | None, int]`, `pause(actor, batch_id)`, `resume(actor, batch_id)`, `retry_failed(actor, batch_id)`, `current(kind) -> AnalysisBatch | None`; job kind `"batch"` runs `runner.start` (or `resume` when the batch is paused).

- [ ] **Step 1: Write failing tests** (fakes from `tests/resume_builder/fakes.py`): `test_one_cv_makes_one_worker_and_four_make_four`; `test_each_worker_gets_only_its_own_cv` (the fake model records the text it was given; no other CV's text appears); `test_results_are_collected_without_overwriting`; `test_close_waits_for_every_worker`; `test_one_failing_cv_leaves_the_others_done_and_the_batch_partial`; `test_a_transient_model_error_is_retried_then_succeeds`; `test_a_cv_deleted_during_the_batch_is_skipped`; `test_a_restarted_batch_does_not_read_or_ask_the_model_again_for_finished_cvs` (counts model calls); `test_unconfigured_gateway_fails_every_cv_with_model_not_configured_and_the_batch_failed`; `test_step_functions_are_idempotent` (run twice, same stored result, one embed call); `test_start_analyze_skips_busy_and_already_read_cvs_and_creates_one_batch`; `test_second_start_for_the_same_cvs_creates_no_second_batch`; `test_start_rate_creates_pairs_then_one_batch`; `test_pause_and_resume_through_the_service_are_audited`.
- [ ] **Step 2:** Run `python -m pytest application/tests/resume_builder -q -k batch`. Expected: FAIL.
- [ ] **Step 3:** Split `IngestJob.run` and `RateJob._work` into the step functions (the old `run` methods now call the steps in order, so the old job kinds keep working until the graph is proven). Build the graph from the kit: each step wrapped with `isolated` and `gate`, dispatch with `dispatch`. `analyze` and `choose` call `BatchService`; they keep their current return values for the screens.
- [ ] **Step 4:** Run `python -m pytest application/tests -q`. Expected: PASS, no existing test removed.
- [ ] **Step 5: Commit.**

### Task 9: Setting `analysis_concurrency`

**Files:**
- Modify: `application/app/modules/settings/fields.py`, `application/app/module.py` (`LiveValues`), `application/app/modules/settings/live.py` (`LiveView` mapping and `_build`), `application/app/modules/settings/__init__.py` (`env_defaults`, `AppSettings`), `shared/ai_kit/ai_kit/settings.py` (`analysis_concurrency: int = Field(2, ge=1, le=32)`), `.env.example`, `compose.yaml` (pass `ANALYSIS_CONCURRENCY`), the Settings template if sections are listed by hand
- Test: `application/tests/settings/test_fields.py`, `test_live.py`, `test_service.py`, `test_wiring.py`; `shared/ai_kit/tests/test_settings.py`

**Interfaces:**
- Produces: `Field("analysis_concurrency", "CVs analyzed at the same time", "api", "int", 1, 32)`; `LiveValues.analysis_concurrency: int`; `settings.analysis_concurrency` through `LiveView`; `Services.batches` reads it through `lambda: settings.analysis_concurrency`.

- [ ] **Step 1: Write failing tests:** `test_analysis_concurrency_accepts_1_to_32_and_refuses_0_and_33`; `test_a_snapshot_without_the_field_uses_the_env_default` (as the existing "field added after the snapshot" case); `test_live_value_changes_after_reload`; `test_env_default_is_2`; the form shows the field in API Management.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement by following how `context_size` is carried through every file listed.
- [ ] **Step 4:** Run `python -m pytest application/tests/settings shared/ai_kit/tests/test_settings.py -q`. Expected: PASS.
- [ ] **Step 5: Commit.**

### Task 10: Batch status on the screens, with Pause, Resume and Retry failed

**Files:**
- Create: `shared/ui_kit/ui_kit/components/batch_status/batch_status.html`, `batch_status.css`
- Modify: `shared/ui_kit/ui_kit/models.py` and `__init__.py` (a `BatchProgress` dataclass: `label`, `done`, `failed`, `total`, `status`, `batch_id`), `application/app/modules/resume_builder/web/people.py`, `web/matches.py` (routes `POST /batches/{batch_id}/pause`, `/resume`, `/retry`), `templates/people_region.html`, `templates/results_region.html`, `presenters/` (one function `batch_progress(batch) -> BatchProgress | None`, used by both pages)
- Test: `shared/ui_kit/tests/test_components.py`; `application/tests/resume_builder/test_web.py`

**Interfaces:**
- Consumes: `job_progress` macro, `BatchService.current/pause/resume/retry_failed`.
- Produces: macro `batch_status(progress)` rendering the counts, a `job_progress` bar, and the buttons that fit the status (Pause while running; Resume while paused; Retry failed when `failed > 0` and the batch is not running). Polling continues while the batch is `pending`, `processing` or `paused` with work left.

- [ ] **Step 1: Write failing tests:** `test_batch_status_shows_counts_and_the_right_buttons` for running, paused, partial and completed; `test_people_page_shows_the_batch_while_analyzing`; `test_pause_resume_and_retry_routes_call_the_service_and_return_the_region`; `test_routes_need_the_same_permission_as_starting` (a user who cannot rate cannot pause a rate batch).
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement. The same macro and presenter serve People and Requirements; neither page has its own copy.
- [ ] **Step 4:** Run `python -m pytest shared/ui_kit/tests application/tests/resume_builder/test_web.py -q`. Expected: PASS.
- [ ] **Step 5: Commit.**

### Task 11: Compare page

**Files:**
- Create: `application/app/modules/resume_builder/presenters/compare.py`, `templates/compare.html`, `shared/ui_kit/ui_kit/components/compare_matrix/compare_matrix.html`, `compare_matrix.css`, `compare_matrix.js` (open and close a quote)
- Modify: `web/matches.py` (`GET /requirements/{requirement_id}/compare`), `templates/results_region.html` (tick boxes and **Compare selected**), `matching/service.py` (`compare(requirement_id, person_ids) -> Comparison`), `shared/ui_kit/ui_kit/models.py` and `__init__.py` (`CompareMatrix`)
- Test: `application/tests/resume_builder/test_compare.py`, `test_web.py`

**Interfaces:**
- Produces: `Comparison` (`requirement`, `candidates: list[Candidate]`, `rows: list[CompareRow]`, `only_this: dict[person_id, list[str]]`, `nobody: list[str]`); `CompareRow` (`criterion`, `kind`, `cells: dict[person_id, Verdict]`). Route accepts `people` repeated 2 to 5 times.

- [ ] **Step 1: Write failing tests:** `test_compare_has_one_row_per_criterion_must_first`; `test_cells_carry_the_verdict_and_quote`; `test_unchecked_is_shown_as_not_checked_not_as_not_met`; `test_only_this_and_nobody_rows`; `test_compare_never_calls_the_model` (the fake model counts zero calls); `test_one_person_or_six_people_is_refused_with_a_message`; `test_duplicate_ids_count_once`; `test_unknown_or_unrated_person_is_left_out_and_noted`; `test_page_shows_the_decision_note_and_no_personal_attributes`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement from stored ratings through `RatingService.evaluate`; build the table on the existing `table` and `card` components.
- [ ] **Step 4:** Run `python -m pytest application/tests/resume_builder/test_compare.py application/tests/resume_builder/test_web.py -q`. Expected: PASS.
- [ ] **Step 5: Commit.**

### Task 12: Documents, README and the full run

**Files:**
- Modify: `README.md` (Resume Builder section, Settings section, environment table, Test section), `docs/resume_builder/design.md` (status: built, and a "Built differently from this design" list), `docs/settings/design.md` (same), `docs/architecture.md` (the shared kit), `.env.example`

- [ ] **Step 1:** Update the README: parallel analysis, Pause, Resume, Retry failed, the Compare page, `ANALYSIS_CONCURRENCY`, the checkpoint tables created by the `migrate` service, and the worker running one batch at a time.
- [ ] **Step 2:** Mark both designs built, and list every place the build differs from them.
- [ ] **Step 3:** Run the whole suite: `python -m pytest shared/ai_kit/tests shared/ui_kit/tests application/tests -q`. Expected: all pass; Postgres tests run once with `TEST_PGVECTOR_URL` set and the result is reported.
- [ ] **Step 4:** Start the stack (`docker compose up`), upload 4 CVs, press Analyze with `ANALYSIS_CONCURRENCY=2`, and confirm in the worker log that two run at a time; pause, resume and retry once; open Compare on a rated requirement. Report what was seen, not what was expected.
- [ ] **Step 5: Commit.**
