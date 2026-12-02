# Rating Subgraph (Stage B) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rating one CV runs as a LangGraph subgraph (`plan`, `judge` per part, `save`, `score`, looping) with shared state, pausable between steps, with the sub-step shown in the batch activity list.

**Architecture:** `RateJob._work`'s loop moves into a compiled subgraph in `matching/rating_graph.py`, called from the existing `rate` step so it inherits the batch graph's checkpointer. A long CV fans out one `judge` worker per part (`Send`), merged by a reducer that keeps the best verdict per criterion. The activity list keeps reading the `batch_item` table, which gains a `detail` column.

**Tech Stack:** Python 3.12, LangGraph 1.2.25, SQLAlchemy, Alembic, pytest.

**Spec:** `docs/resume_builder/rating_subgraph.md` (approved 2026-12-02, stage B). Stage A is out of scope.

## Global Constraints
- No new dependency; no `deepagents`; no LangChain model classes. Model calls stay behind `Judge` and `LanguageModel`.
- `shared/ai_kit` stays generic: no Resume Builder names, tables or imports there.
- Same replies give the same stored answers, ratings, scores and failure codes as today; `tests/resume_builder/test_ratings.py` and `test_judge.py` pass unchanged.
- No CV text in graph state, checkpoints or logs: state holds ids, counts, criterion texts and verdict dicts only.
- Every new column is `Text`; `tests/test_text_columns.py` passes.
- Verdicts are kept in state as plain dicts (`criterion`, `kind`, `verdict`, `quote`), not the `Verdict` dataclass, so the checkpoint serializer needs no allowlist.
- Model calls per CV are no more than today for the same CV.
- New branch from the newest `main` (the `fix/judge-fixed-size-verdicts` work must be merged first, or the branch cut from it); linear history per the `git-workflow` skill. Commits end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
- README, `docs/resume_builder/design.md` and the data-flow diagram are updated before done (Task 5).

## Review Focus
- A pause landing inside the subgraph is not counted as a failure and the CV is not marked failed (Task 1 test).
- A resumed run asks the model nothing for criteria already saved (Task 3 pause/resume test).
- The CV is deleted between `plan` and `save`: the run stops as `Skip`, nothing is written (Task 3).
- A CV with 3 parts where each part answers different criteria: verdicts merge to the best per criterion (Task 3).
- The model leaves criteria out in every round: pairs fail `model_bad_reply`, no endless loop (Task 3).

---

### Task 1: `isolated` lets pause and resume signals through

**Files:**
- Modify: `shared/ai_kit/ai_kit/graph/isolated.py`
- Test: `shared/ai_kit/tests/test_graph_steps.py`

**Interfaces:**
- Produces: `isolated(...)` unchanged signature; behavior: an exception that is a `langgraph.errors.GraphBubbleUp` is re-raised, never retried or turned into a failed outcome.

- [ ] **Step 1: Write the failing test** `test_a_graph_interrupt_is_not_a_failure` in `test_graph_steps.py`: a step that raises `GraphInterrupt()` run through `isolated(...)`; assert the call raises `GraphInterrupt` (use `pytest.raises`), and the step was called once (no retry).
- [ ] **Step 2: Run** `cd shared/ai_kit && ../../.venv/bin/pytest tests/test_graph_steps.py -q`. Expected: the new test FAILS (the interrupt is swallowed into a failed outcome).
- [ ] **Step 3: In `isolated.run`, add `except GraphBubbleUp: raise` before `except Exception`** (import from `langgraph.errors`), next to the existing `Skip` re-raise.
- [ ] **Step 4: Run** the same command. Expected: all pass.
- [ ] **Step 5: Commit** `fix: let pause signals pass through the retry wrapper`.

---

### Task 2: `batch_item.detail` and its display

**Files:**
- Create: `application/migrations/versions/0015_batch_item_detail.py`
- Modify: `application/app/modules/resume_builder/batches/models.py` (`BatchItem.detail`), `batches/repository.py`, `presenters/batches.py`
- Test: `application/tests/resume_builder/test_batch_repository.py`, `test_batch_activity_presenter.py`, `test_migrations.py` passes unchanged

**Interfaces:**
- Produces: `BatchItem.detail: Mapped[str]` (Text, default `""`); `BatchRepository.detail(batch_id: str, resume_id: str, text: str) -> None` (sets `detail` and `updated_at`; unknown CV changes nothing); `BatchRepository.activity(..., event="start")` also clears `detail`; `finish_item` and `reset_failed_items` clear it.
- Presenter: `_doing(item)` for a `running` item returns `f"{step label} · {detail}"` when `detail` is set, else the step label alone.

- [ ] **Step 1: Write failing tests:** `test_detail_is_shown_then_cleared_when_the_next_step_starts` (repository: `detail(..., "judging part 2 of 3")`, read `items`, assert; then `activity(..., "start")`, assert `""`); `test_a_running_cv_shows_its_detail` (presenter: item `running`, step `rate`, detail `"judging part 2 of 3"`; assert `"Rating against the requirement · judging part 2 of 3" == row["doing"]`).
- [ ] **Step 2: Run** `cd application && ../.venv/bin/pytest tests/resume_builder/test_batch_repository.py tests/resume_builder/test_batch_activity_presenter.py -q`. Expected: FAIL (no `detail`).
- [ ] **Step 3: Add the column, the migration (`revision = "0015"`, `down_revision = "0014"`, `op.add_column` with `sa.Text(), nullable=False, server_default=""`, drop in downgrade), the repository method and the presenter change.**
- [ ] **Step 4: Run** the two test files plus `tests/resume_builder/test_migrations.py tests/test_text_columns.py`. Expected: pass.
- [ ] **Step 5: Commit** `feat: show a detail line for what a CV's step is doing`.

---

### Task 3: The rating subgraph

**Files:**
- Create: `application/app/modules/resume_builder/matching/rating_graph.py`
- Test: `application/tests/resume_builder/test_rating_graph.py`

**Interfaces:**
- Consumes: `Judge.assess(criteria: list[dict], text: str) -> list[Verdict]`; `RatingService.missing(resume, requirements) -> list[dict]` and `refresh_answered(person_id, keys, requirement_ids)`; `RatingRepository.mark(ids, status, code="")` and `save_answers(resume_id, rows) -> bool`; `split`, `criterion_key`, `best`, `render`, `PART_OVERLAP`, `BATCH` (all as imported by `rate_job.py` today).
- Produces:
  - `class RatingGraph(repository, store, ratings, judge, text_limit, pending, is_paused, report)` where `pending: Callable[[str], Awaitable[list[tuple[RatingState, Requirement]]]]` (RateJob's `_pending`), `is_paused: Callable[[str], Awaitable[bool]]`, `report: Callable[[str, str, str], Awaitable[None]]` called as `report(batch_id, resume_id, detail)`.
  - `async def RatingGraph.run(self, resume_id: str, batch_id: str = "") -> bool` — runs the compiled subgraph; returns True when some pair failed `model_bad_reply`; raises `Skip` if the CV is gone or deleted mid-run.
  - State `RatingGraphState` (TypedDict): `resume_id: str`, `batch_id: str`, `round_criteria: list[dict]`, `parts: int`, `part: int`, `verdicts: Annotated[list[dict], merge_verdicts]`, `tried: list[str]`, `failed: bool`, `gone: bool`. `merge_verdicts(old, new)` keeps, per criterion text, the dict whose verdict ranks best (reuse `best` via `Verdict(**d)`).
  - Nodes: `plan` (mark pending pairs `processing`, compute `round_criteria` = up to `BATCH` missing criteria whose key is not in `tried`, `parts = len(split(text, limit, PART_OVERLAP))` or 1, report `"planning"`), router `after_plan` returning `[Send("judge", {**state, "part": i}) for i in range(parts)]` or `"score"` when `round_criteria` is empty, `judge` (one part, `Judge.assess`, report `f"judging part {part+1} of {parts}"`, returns `{"verdicts": [dicts]}`), `save` (save non-`not_checked` verdicts for this round's criteria only, extend `tried`, `refresh_answered`; set `gone` when `save_answers` is False), router `after_save` (`"plan"` if not `gone` and more pending criteria, else `"score"`), `score` (mark pairs `ready` or `failed`/`model_bad_reply` exactly as `_work`'s tail does, set `failed`).
  - Every node starts with the pause gate: if `is_paused(batch_id)` is true, call `langgraph.types.interrupt({"batch_id": batch_id})`; skipped when `batch_id` is empty.
- Judged text is never put in state: `judge` renders the CV text from the CV row itself and takes part `part`.

- [ ] **Step 1: Write failing tests** in `test_rating_graph.py` using the existing `world`, `brain`, `upload`, `require`, `choose(..., run_jobs=False)` helpers from `test_ratings.py` (move shared helpers into `conftest.py` only if importing them is awkward) and `s.rate`:
  - `test_one_round_rates_every_pair_like_before`: same asserts as an existing simple rating test (pair `ready`, one score).
  - `test_a_long_cv_is_judged_in_parts_and_merged`: set `settings.text_limit` small so the CV splits into 3 parts; fake model answers a different criterion per part; assert every criterion has its verdict and `report` was called with `"judging part 1 of 3"`..`3 of 3` (collect via a recording `report`).
  - `test_nothing_to_ask_goes_straight_to_score`: all answers already saved; assert the model is not called.
  - `test_the_model_leaving_criteria_out_fails_the_pairs_once`: `brain.omit` set; `run()` returns True, pairs `("failed", "model_bad_reply")`, and the model was asked a bounded number of times (assert `len(brain.judged)` equals `ASKS`-times-rounds for one batch, i.e. no loop).
  - `test_a_cv_deleted_before_save_raises_skip`: `report` deletes the CV when called with `"judging part 1 of 1"`; assert `Skip` and no `CriterionAnswer` rows.
  - `test_pause_inside_the_subgraph_stops_and_resume_asks_nothing_saved`: wrap `RatingGraph` in a one-node parent `StateGraph` with `InMemorySaver`; `is_paused` true on first call then false; assert the first `ainvoke` returns `"__interrupt__"`, resume with `Command(resume=True)` finishes, and `brain.judged` has no criterion asked twice.
- [ ] **Step 2: Run** `cd application && ../.venv/bin/pytest tests/resume_builder/test_rating_graph.py -q`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement `rating_graph.py` as specified.** Compile once per `RatingGraph` (in `__init__`). Invoke with `await self._graph.ainvoke(initial_state)` so the parent's config reaches it through the running context; if the pause test shows the parent's checkpointer is not used, pass `config=langgraph.config.get_config()` explicitly.
- [ ] **Step 4: Run** the new file. Expected: pass.
- [ ] **Step 5: Commit** `feat: rate a CV as a subgraph of plan, judge, save and score`.

---

### Task 4: Wire the subgraph into `RateJob`, the steps and the container

**Files:**
- Modify: `application/app/modules/resume_builder/matching/rate_job.py`, `batches/steps.py`, `container.py`
- Test: existing `tests/resume_builder/test_ratings.py`, `test_batch_graph.py`, `test_services.py` pass unchanged; add one test to `test_batch_graph.py`

**Interfaces:**
- Consumes: `RatingGraph.run(resume_id, batch_id="") -> bool` (Task 3); `BatchRepository.detail(...)` (Task 2); `is_paused` closure in `container.py`.
- Produces: `RateJob.__init__(..., judge, text_limit, graph: RatingGraph | None = None)`; `RateJob.rate(self, resume_id: str, batch_id: str = "") -> None` (same raise/skip rules, now via `graph.run`; `_work` is removed); `cv_steps` passes `state["batch_id"]` to the rate step only (ingest steps keep their one-argument call).

- [ ] **Step 1: Write failing test** `test_rating_batch_shows_the_substep_detail` in `test_batch_graph.py`: run a rate batch with a recording `BatchRepository.detail`; assert it was called with `"judging part 1 of 1"` for the CV.
- [ ] **Step 2: Run** `cd application && ../.venv/bin/pytest tests/resume_builder/test_batch_graph.py -q`. Expected: FAIL.
- [ ] **Step 3: Change `RateJob.rate` to call `self._graph.run(resume_id, batch_id)` and raise `ModelError("model_bad_reply")` when it returns True; build `RatingGraph` in `container.py` with `pending=rate._pending` semantics (construct `RateJob` first, then attach), `is_paused` and `report=batch_repository.detail`; make `cv_steps`' rate step pass the batch id. The legacy `RateJob.run` calls `rate(resume_id)` with an empty batch id, so it has no pause gate.**
- [ ] **Step 4: Run** `../.venv/bin/pytest tests/resume_builder -q`. Expected: all pass, including every existing rating test unchanged.
- [ ] **Step 5: Commit** `refactor: RateJob runs the rating subgraph`.

---

### Task 5: Docs, full suite, ship

**Files:**
- Modify: `README.md`, `docs/resume_builder/design.md` (revision 7 note pointing to `rating_subgraph.md`), `system_designs/resume_builder/data_flow.drawio` (extend the activity note: sub-steps plan, judge per part, save, score)

- [ ] **Step 1: README:** one paragraph under Batches: a long CV is judged part by part, the list shows the sub-step, Pause can stop between sub-steps. Design note and diagram note as above.
- [ ] **Step 2: Run all suites:** `(cd shared/ui_kit && ../../.venv/bin/pytest -q) && (cd shared/ai_kit && ../../.venv/bin/pytest -q) && (cd application && ../../.venv/bin/pytest -q)`. Expected: all pass.
- [ ] **Step 3: Commit** `docs: describe the rating subgraph`. Then, only when the owner asks, push, raise the PR and merge per the `git-workflow` skill.
- [ ] **Step 4: Manual check in Docker** (owner or builder): rate a CV with 2 or 3 parts, watch "Doing" change through the sub-steps, Pause mid-rating, Resume, and confirm nothing is rated twice.
