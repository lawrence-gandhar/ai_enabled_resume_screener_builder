# Resume Builder: Module Design

Date: 2026-11-30
Status: **Version 2 approved 2026-11-30, partly built.** People and profiles (stage 1) and stored ratings (`plans/2026-12-01-stored-ratings.md`) are built; BA editing, merge and the CV editor are not. **Revision 3 (manual analyze, and rating of chosen CVs) is built** (`plans/2026-12-01-manual-analyze-rate.md`).
Data flow: `system_designs/resume_builder/data_flow.drawio`
Original diagram: `system_designs/resume_builder.drawio`
System shape: `docs/architecture.md` (one web application made of modules)

Items marked *(call)* were decided while writing the design and can be changed.
Revised 2026-12-01: CVs are read once and answers are reused.
Revision 3, 2026-12-01: nothing is analyzed or rated until the BA or admin clicks. The model never starts on its own.
The admin also chooses which CVs are rated against which requirements; a CV sent for one kind of role is not matched to another unless chosen.
Revision 4, 2026-12-02: **approved and built 2026-12-02** (`plans/2026-12-02-parallel-analysis.md`). Parallel, pausable, retrying and resumable analysis with LangGraph on a shared kit, and a Compare page. See "Revision 4" at the end.

## Intent

The BA team needs one record per person with all their details in PostgreSQL, a list of everyone who meets a requirement with met and unmet skills highlighted, and CVs they can edit and generate when they choose.

Version 1 falls short: every uploaded PDF is an unlinked candidate holding only text and vectors, only 10 are assessed, only the top 3 are explained, and a generated CV cannot be edited and is overwritten on regeneration.

## Goals
- Analyzing an uploaded CV creates or updates a person and stores all their details.
- The BA decides when the model runs, and on what.
- The screens stay usable with thousands of requirements.
- A person has many CVs: uploaded files and created ones.
- The BA team edits CVs and adds sections, experience and skills.
- Everyone chosen for a requirement who reaches its pass score is listed, with evidence per skill.
- A CV is generated only when the BA asks.

## Not included
BA accounts (the shared admin login stays), candidate logins, upskill list, approval, email, templates and other layouts, OCR, Word files, skill synonym tables, importing from Data Management.

## Failure even if it works
- The model inventing experience.
- BA additions indistinguishable from what the person claimed.
- BA edits silently overwritten.

## Approaches to matching

| Approach | Trade-off |
|---|---|
| **Rate each CV once, keep every answer (chosen)** | A criterion asked before costs nothing; evidence split over CVs is not added up |
| One rating of the combined profile | Faster, but no score per CV to choose between |
| Score cached per requirement | Simple, but similar requirements share nothing |
| Reuse answers for similar meaning | Earlier ranking, but can borrow wrong answers |

Chosen by the product owner: each CV has its own score as well as a combined one, and answers are reused only for the same criterion.

## Approaches to starting the model (revision 3)

| Approach | Trade-off |
|---|---|
| **Rate one requirement at a time (chosen)** | Short, predictable runs that answer "who fits this job?"; rating many requirements takes a click on each |
| Tick several requirements and CVs | More flexible; needs a new selection screen and runs can get long |
| Choose pairs from either side | Added by the product owner: several CVs for one requirement, or one CV for several requirements |
| Automatic rating of everything (previous design) | No clicks; with 1,000 requirements of 5 distinct criteria, an estimated 1.7 hours of model time per CV |

For CVs not chosen: **suggestions only** (chosen) keeps earlier matches first without scoring anyone; showing nothing loses that; scoring everything can show unrelated CVs under a role.

Chosen by the product owner: manual start, pairs chosen from either side, suggestions only. The estimate assumes 8 criteria per request and 10 seconds per request.

## Data (migrations `0004` to `0007`, one per build stage that changes tables)

| Table | Contents |
|---|---|
| `person` | name, email (unique when present, ignoring case), phone, location, links, headline, summary, fields corrected by the BA, other emails *(call)* |
| `person_skill`, `person_experience`, `person_education`, `person_certification`, `person_project`, `person_section` | One row per item. `person_section` holds anything else: languages, awards, custom. Each row has origin (`cv` or `ba`), source resume, who and when, a normalised key and a hidden flag |
| `resume` | Gains `person_id` and `extracted` (what was read from that file) |
| `cv_document` | Replaces `tailored_cv`: person, optional requirement, title, content, removed items, status. Many per person and requirement |
| `requirement` | Gains `pass_score`, 1 to 10, default 7 |
| `criterion_answer` | One CV's answer to one criterion: verdict and quote. Replaces `match_run` and `match_result` |
| `rating` | Score per requirement and person: one row per CV and one combined |
| `rating_state` | One row per chosen pair of CV and requirement, with its progress and failure. A pair with no row is not rated or listed |

## Upload and analysis

Upload: PDF → check file → save, shown as **Not analyzed**. No model is called.

**Analyze** (clicked): text → vectors → model extracts every detail into a fixed shape → code keeps only what is found in the text → saved on the resume → person profile rebuilt.

- PDF only (checked by content), up to 100 MB (10 MB until 2026-12-01) and 20 pages, several at once. Identical files are rejected.
- Status: not analyzed, queued, processing, analyzed, failed (reason shown).
- **Analyze** on one file, **Analyze selected** for ticked files, or **Analyze all** for every file not analyzed. One job per file.
- A person appears only after their CV is analyzed, because the name and email come from the analysis. Until then the file is listed on People under **CVs not analyzed**.
- A CV is analyzed once. **Analyze** is offered only for a file not analyzed or failed; to force it again, delete and upload the file. Scanned PDFs fail with a clear message.
- The same email attaches the CV to that person; otherwise a new person is created. A CV without an email is flagged, and the person takes the file name if no name is read.
- Long CVs are read in several parts and the parts combined *(call)*.
- Items that could not be verified in the text are listed on the CV so the BA can add them by hand *(call)*.

### Building the profile
The profile is all of the person's extractions combined, duplicates removed by key *(call)*. The newest CV wins for contact details, headline and summary *(call)*.

- Rows the BA added, corrected or hid are never overwritten, and their keys are never recreated from a CV.
- Personal fields the BA corrected are not overwritten.

### Merge, move and delete
- **Merge** two people: CVs and rows move to the chosen person, whose personal fields are kept; the other email is remembered so later uploads attach correctly *(call)*.
- **Move** a wrongly attached CV to another or a new person; both profiles are rebuilt.
- Deleting a CV removes its file and vectors and rebuilds the profile. BA additions stay.
- Deleting a person removes their files, vectors, profile, matches and CVs.

## Requirements
Title, description, must-have skills, nice-to-have skills, optional minimum years, pass score. No size limit on description or skill lists.

## Matching

### Choosing
- The admin chooses pairs of CV and requirement, from either side: on a requirement's matches page tick one or more CVs; from a CV on a person's page tick one or more requirements. Then **Rate selected**.
- Only chosen pairs are scored, listed or shown as fitting. Saving a requirement and analyzing a CV choose nothing.
- **Remove** takes a pair out of the results; its saved answers are kept *(call)*.
- Only analyzed CVs can be chosen.

### Suggestions
- Both choosing lists put likely matches first, from listed skills and saved answers, so earlier matches come up first for a similar requirement. They show which criteria are already known to be met and how many would be asked, with no score and no model call.
- Tick boxes apply to the page shown; search narrows the list (person or file name, or requirement title) *(call)*.

### Rating
- The model judges criteria only when **Rate selected** or **Rate again** is clicked. There is no shortlist.
- Only criteria with no saved answer and no matching skill are asked. One job per CV, run in the background, asks a criterion shared by several chosen requirements once.
- A criterion is the same as an earlier one when it matches ignoring case, spacing and punctuation. Its saved answer is reused, also after the earlier requirement is deleted.
- Step 1, stored data: a criterion equal to a skill read from the CV is met (keeping `+` and `#` so that C, C++ and C# stay different *(call)*).
- Step 2, model: the remaining criteria are judged against the CV's stored reading, redacted, as met, partial or not met, with a quote. A quote not found counts as not met. Eight criteria per request. Neither the PDF nor its raw text is used.
- A criterion the model leaves out of its reply is not saved; that pair is marked failed, and **Rate again** tries again.
- Score, computed by code: must-have weight 3, nice-to-have 1; met = 1, partial = 0.5; `score = 1 + round(9 × weighted fraction)`.
- **Combined score** *(call)*: for each criterion the best answer from the person's CVs chosen for that requirement, plus skills the BA added. CVs not chosen do not count. The model does not add up evidence spread over CVs.
- A person meets the requirement when the combined score is at least the pass score.
- The highest scoring chosen CV is recommended, the newest on a tie.
- A criterion not yet judged shows as **Not checked**, adds nothing, and marks the score provisional.
- Editing a requirement updates its chosen pairs from stored data; new criteria stay **Not checked** until **Rate again** *(call)*.
- The years criterion reads "At least N years of work experience" *(call)*.
- Changing the chat model does not re-rate *(call)*.

### Size
- No screen asks the database once per requirement while it loads.
- Requirements, results, choosing lists and a person's ratings are paged, 25 to a page, and requirements can be searched by title *(call)*.
- People shows each person's five best fitting requirements and "+N more", which opens the person *(call)*. Every skill is still shown.
- A person's ratings list fitting requirements first.

## CVs

- **Generate CV**, from the results list or a person: the model writes from the whole profile, tailored to the requirement. Anything the profile does not support is removed and listed. The summary is marked for review.
- **New CV from profile**: no model, for manual writing *(call)*.
- Editor: edit, reorder and remove text; add skills, experience, education, certifications, projects and custom sections.
- A newly added item is also saved to the person with origin `ba` and counts in later matching. Rewording or removing something in one CV leaves the profile alone *(call)*.
- BA-added items are badged on screen but not in the PDF. A note lists them before download *(call)*.
- Generating again creates a new CV. Uploaded originals are never changed and can be downloaded.
- Deleting a requirement keeps its CVs and drops their link to it *(call)*.
- One built-in layout, PDF made with WeasyPrint with external loading disabled.

## Screens (reuse `shared/ui_kit`)

| Screen | Contents |
|---|---|
| Dashboard | Counts (people, CVs, failed uploads, requirements), recent activity, services including the AI gateway |
| People (replaces Resumes) | Upload area; **CVs not analyzed** with tick boxes, **Analyze selected** and **Analyze all**; searchable table, merge; every skill and the best fitting requirements as badges |
| Person | Skills as badges and other details, with origin badges; add, correct and hide; uploaded CVs, each with the requirements it fits, **Analyze** where needed or **Choose requirements**, and created CVs; combined and per-CV score for every chosen requirement, marked as fitting, below the pass score or not checked yet, with rating status, any failure and **Rate again** |
| Requirements | Paged, searchable list; add and edit in the side panel, including pass score |
| Results | **Choose CVs** list with tick boxes and **Rate selected**; chosen CVs not fully rated, with any failure, **Rate again** and **Remove**; progress; **Meets requirement** and **Below pass score** lists; each person is a table row with one coloured dot per criterion (scrolls sideways, name and combined score stay in view); clicking the name expands it to the combined verdicts and each CV's score and evidence; View person, Create CV, Download, Remove |
| Choose requirements | From one CV: searchable list of requirements with tick boxes, likely matches first, and **Rate selected** |
| CV editor | Sections with add, edit and reorder; preview; download PDF |
| Audit log | As in Data Management |

```
Meets requirement (4)                         pass score 7
  Asha R.   9/10  [Python met][SQL met][Docker partial][AWS not met]   [View] [Generate CV]
  Ben K.    7/10  [Python met][SQL met, BA][Docker not met]            [View] [Generate CV]
```

Highlighting uses colour and a mark or word, never colour alone.

## AI gateway connection
- All model traffic goes to one OpenAI-compatible gateway, so it can be monitored there. Chat uses `/v1/chat/completions`, embeddings use `/v1/embeddings`.
- Settings: since the Settings module ([design](../settings/design.md)) these are changed on the **Settings** page; the `.env` names below are first-start defaults. `LLM_URL` (may be empty; AI jobs then fail with a message saying so), `LLM_CHAT_KEY`, `LLM_EMBED_KEY` (a portal key covers one service, so there are two), `LLM_CHAT_MODEL`, `LLM_EMBED_MODEL`, request timeout, context size (used only to size prompts).
- Structured replies use `response_format` with a JSON schema; the reply must still match the schema.
- The address must be reachable from inside Docker: `127.0.0.1` or `localhost` there means the container itself.
- Models must be started in the portal and granted to the key's user. Rate limits and quotas apply; a refused key or a limit is reported as such. The embedding model must return 768 dimensions. The dashboard check lists `/v1/models` with the chat key (the gateway lists only chat models there) and sends one short text to `/v1/embeddings` with the embedding key; it shows whether both models answer. Each check counts as one embedding request in the gateway's traffic.

## Existing data *(call)*
Each existing resume gets a person (by email) and an **Analyze** action to extract details. Analyses and saved answers already stored are kept. Scores made before revision 3 are cleared, because no pair was chosen; choosing them again reuses the saved answers. Existing CVs are carried over to `cv_document`. Old match results are cleared.

## Privacy and operations
- Files, vectors and profiles stay in this project's Docker volumes. CV text goes only to the AI gateway address; use a gateway you control, over HTTPS if it is not on your own network.
- Name, email, phone and links are removed before matching, and the model is told to judge only the listed criteria. The screen states that scores assist a person's decision.
- CV text is untrusted: it is passed as data and replies must match a fixed shape. Hidden instructions can still influence a model; the quote check limits this but cannot rule it out. It proves words exist, not that they support the verdict.
- Uploads, views, edits, merges, moves, matches, CV generation, downloads and deletes are audited without CV text. Logs never contain CV text or prompts.
- If the gateway is unreachable, jobs fail with the reason shown, to be started again with **Analyze** or **Rate again**, and the app stays up.
- Permissions gain `MANAGE_PEOPLE`.

## Code to reuse
In `application/app/modules/resume_builder/`: `matching/` (evidence, scoring, judge, redaction), `cv/` (grounding, schema, render), `jobs.py`, `repository.py`, `container.py`, `presenter.py`, and the test fakes. Extraction, profile building and merging go in a new `people/` package, one responsibility per file.

## Risks
Rating time grows with CVs × new criteria on a local model. One worker runs jobs in the order clicked, so an analysis waits behind queued ratings. A queued run cannot be cancelled.

Extraction now carries the whole design, and the module has never run against a real model. Check `qwen3:4b` (or the chosen model) on real CVs during the first build stage.

# Revision 4: parallel, pausable analysis and Compare (approved 2026-12-02)

Items marked *(call)* were decided while writing and can be changed. Built; the differences are listed at the end. Revised the same day: LangGraph owns state, pause, resume and retry, and the generic parts live in a shared kit.

## Intent
Clicking **Analyze** (People) or **Rate** (Requirements) on several CVs should run them side by side, survive a slow or briefly unavailable model server without losing finished work, let the admin pause and resume a batch, and let a BA put several candidates next to each other for one requirement.

Today each CV is a separate Celery job, but the worker runs one job at a time (`--concurrency=1`), so they run one after another. A timeout, a 429 or an unreachable server fails the CV at once, and a retry starts the CV again from the PDF. There is no batch to show "5 of 8 done, 1 failed", no pause, and nothing compares candidates. The "turn an error into a code on the row" rule is also written twice (`jobs.guarded` and `RateJob.run`).

## Goals
- Selected CVs run in parallel, up to a limit the admin sets on the Settings page.
- LangGraph holds the batch's state. A temporary model failure is retried by its retry policy; a lasting one marks that CV failed and the rest go on.
- The admin can **Pause** a batch and **Resume** it later, and can **Retry failed** CVs. An interrupted batch (crash, restart) continues from its last finished step through the same Resume. Finished CVs and steps are not repeated.
- A batch shows how many CVs are waiting, running, done, failed and paused.
- A **Compare** page puts 2 to 5 candidates side by side for one requirement, using the stored ratings.
- **Nothing is written twice.** Every generic piece is a function in a shared kit that any module can call. Resume Builder supplies only its steps and its screens.

## Not included (each needs its own design, one at a time)
Word files; page, heading and table preservation in extracted text; keyword search, rank fusion, reranking and a context builder; recruiter review of findings; token, cost and latency metrics; an evaluation set; REST endpoints; tenants; per-provider limits; LangChain; an Ollama service in compose (for local work point the gateway address at Ollama's OpenAI-compatible `/v1`). Moving interview question generation onto the shared kit is possible later and is not part of this.

## Failure even if it works
- One CV's text, answers or quotes reaching another CV's prompt, cache or query.
- A failed CV vanishing from the batch instead of being shown as failed.
- A second analysis of a CV already read, or a second model answer for a criterion already stored.
- The model starting on its own. Revision 3 stands: only a click (Analyze, Rate, Resume, Retry failed) starts it.
- The same retry, error-mapping, concurrency or progress code copied into more than one place.

## Constraints
- Litestar and HTMX pages; reusable templates and one CSS file per component; no new service. The batch runs inside the existing Celery worker.
- Python 3.12. New libraries: `langgraph` (1.2.x) and `langgraph-checkpoint-postgres` (3.2.x), which uses the `psycopg` 3 already installed.
- Model calls keep going through `LanguageModel`, `Embedder` and `ModelError`. Graph code imports no model client.
- Text columns for every new column. Scores stay computed by `matching/scoring.py`, never by the model.

## Approaches
| Approach | Trade-off |
|---|---|
| **A. One LangGraph batch graph inside Resume Builder, one `Send` per CV, built on a shared kit (chosen by the product owner)** | A shared limit, step-level resume, retries, pause and a barrier; adds two libraries and checkpoint tables |
| B. Raise Celery concurrency only | Parallel with no new library, but each job still repeats from the start, no pause, no shared limit |
| C. A new module for screening | Duplicates upload, status, people and ratings that already exist |

The product owner chose A, asked that LangGraph manage state, pause, resume and retry, and asked for reusable functions.

## Shared kit: `shared/ai_kit/ai_kit/graph/`
Each file does one job and knows nothing about resumes. Resume Builder and any later module call them; none of it is copied.

| File | What it gives | Used by |
|---|---|---|
| `failures.py` | `failure_code(error)`: `Rejected` and `ModelError` give their code, anything else logs only the error type and gives `internal_error`; `is_transient(error)` for the three retryable codes. **`jobs.guarded` and `RateJob.run` are changed to call it**, removing their copies. | graph steps, `guarded`, `RateJob` |
| `retry.py` | `TRANSIENT`: one `RetryPolicy` (3 tries, growing pause) that retries only transient errors | every step node |
| `outcome.py` | `Outcome` (id, status `done`, `failed` or `skipped`, error code) and `collect`, the reducer that appends outcomes | batch state |
| `isolated.py` | `isolated(step)`: wraps a step so that a final failure becomes a failed `Outcome` instead of an exception, and later steps for that item are skipped | every worker step |
| `fanout.py` | `dispatch(worker_node, items)`: one `Send` per item; `run_config(thread_id, max_concurrency)` | the dispatcher, the runner |
| `gate.py` | `gate(batch_is_paused)`: a step wrapper that calls `interrupt()` while the batch is paused, so the run stops at that step | every step |
| `checkpoint.py` | `open_checkpointer(settings)` (async Postgres saver for one job) and `setup_checkpointer(settings)` for the `migrate` service | the runner, `migrate` |
| `runner.py` | `BatchRunner`: `start`, `pause`, `resume`, `retry_failed`, `progress`; builds the run config, runs or continues the graph on `thread_id = batch_id`, and updates the batch row | both screens, the job handler |

Screens reuse one batch status partial (progress counts, Pause, Resume and Retry failed buttons, polling) in `shared/ui_kit`, with its own CSS file, and one `BatchService` in Resume Builder that both People and Requirements call. The Analyze and Rate handlers differ only in which CVs and requirements they pass.

## The batch graph (Resume Builder wiring)
State of the batch: `batch_id`, `resume_ids`, `requirement_ids` (empty for Analyze), `outcomes` (reducer `collect`, so workers never overwrite each other), `status`.
State of one worker: `batch_id` and `resume_id` only. A worker loads its own CV.

```
START -> validate (drop unknown or deleted CVs, record them as skipped)
      -> dispatch  one Send("cv_worker", {batch_id, resume_id}) per CV
      -> cv_worker (same node for every CV; at most `analysis_concurrency` at a time)
      -> close     runs after every worker has finished or been recorded as failed
      -> END
```

`cv_worker` is a small graph of steps, each its own checkpointed node wrapped with `isolated`, `gate` and `TRANSIENT`:
`read_pdf` -> `embed` -> `extract` -> `resolve_profile` -> `rate`.
`read_pdf` to `resolve_profile` are the steps of today's `IngestJob.run`; `rate` is today's `RateJob._work`. They are split into step functions that keep their logic and dependencies. A CV already read skips to `rate`; a batch started from Requirements has only `rate`. Steps write to the same places as now (`Resume`, vectors, ratings, people), so People and Requirements keep working unchanged.

State and retry: LangGraph's checkpoints hold the graph position; the batch row holds the status the screens show. A transient error is retried by `TRANSIENT`. When retries run out, or the error is not transient (`model_unauthorized`, `model_missing`, `model_not_configured`, `model_bad_reply`, `Rejected`), `isolated` records the code on the CV (`Resume.status` and `error_code`, as today) and returns a failed outcome. `model_bad_reply` keeps its own bounded re-asks in the judge and writer.

Pause and resume: **Pause** sets `paused` on the batch row. Each step's `gate` checks it before starting and, if set, calls `interrupt()`, so the graph stops at that step with its state saved. A step already talking to the model finishes first; model calls are not cancelled. **Resume** continues the same thread with `Command(resume=...)`. The same Resume continues a batch cut off by a crash or restart. **Retry failed** puts only the failed CVs back in a new run on the same batch.

Isolation: a step reads and writes only its own `resume_id`. Retrieval filters on that `resume_id`. No candidate text goes into batch state; only ids, statuses and error codes do. Logs carry `batch_id` and `resume_id` and never CV text.

## Batch record
New table `analysis_batch` (a migration after the Settings one): `id`, `kind` (`analyze` or `rate`), `requirement_ids`, `resume_ids`, `status` (`pending`, `processing`, `paused`, `completed`, `partial`, `failed`), counts of `done` and `failed`, `created_at`, `updated_at`, `finished_at`. It is the batch's source of truth for status; the checkpointer holds only graph position. Per-CV status stays on `Resume` and on the rating pairs. Starting a batch for a CV already busy skips it, as `is_busy` does now.

## Live batch activity (revision 5)
Problem: the panel only counts done, failed and waiting, so the Admin cannot tell what a running batch is doing and watches the screen.

- **Table `batch_item`** (migration `0014`): one row per CV of a batch (`batch_id`, `resume_id`, unique pair; `step`, `state`, `attempt`, `error_code`, `started_at` of the current step, `updated_at`). States: `waiting`, `running`, `retrying`, `paused`, `done`, `failed`, `skipped`. Created with the batch; rows go with it. It is for display only: the batch row and LangGraph's checkpoints stay the source of truth.
- **Hook:** `pipeline` takes `names` and an optional `on_activity(state, step, event, attempt)`, told `start` and `end` around each step, `retry` from `isolated` (with the next attempt number) and `paused` from `gate` just before `interrupt()`. An error in the hook is swallowed, so display can never fail the work. The kit stays generic: it knows nothing about tables.
- **Wiring:** the container turns those events into `BatchRepository.activity` writes and extends `on_outcome` to `finish_item`. **Retry failed** sets failed rows back to `waiting`.
- **Screen:** under the counts, a table of the CVs most worth watching, at most 8: at work first, then failed, waiting and finished (`BatchRepository.items`). Columns: CV, state, doing (plain step name, `attempt 2 of 3`, or the failure reason), time on this step. A CV at work with no change for an hour (`STALE_AFTER`) shows **Stalled**. The rest are only counted ("+N more not listed"). Rows of deleted CVs are hidden.
- **Refresh:** the panel sits in regions that already poll while work runs, so the list moves without a new route or script.
- Not included: alerts by email, webhook or browser, other modules' jobs, a history of past steps.

## Rating replies: fixed-size answers (revision 6)
Seen with phi4-mini: every reply was `{"verdicts": []}`, valid but empty, so every CV failed. `Judge` now sends a schema per request (`judgement_for(n)`) with `minItems` and `maxItems` equal to the number of criteria and each `criterion` an enum of their numbers, so constrained decoding cannot stop early. Only the schema is stricter; a reply that still comes back short is read as before. The criteria left unanswered are asked again once (`ASKS = 2`), then marked not checked and the CV fails with `model_bad_reply`. A bigger model for rating is a Settings choice, not code.

## Rating as a subgraph (revision 7)
Rating one CV runs as a LangGraph subgraph (`matching/rating_graph.py`) called from the `rate` step: `plan`, then one `judge` worker per part of a long CV (`Send`, results merged by a reducer that keeps the best verdict per criterion), `save`, back to `plan` until nothing is left to ask, then `score`. State is shared with the batch graph through `batch_id` and `resume_id`; the rest is private and holds no CV text. The pause gate runs at `plan`, `save` and `score` (not in `judge`, whose workers run side by side). The sub-step shows in the activity list through `batch_item.detail` (migration `0015`). Full design: `docs/resume_builder/rating_subgraph.md`; stage A (events instead of the table) is not built.

## Starting a batch
**Analyze** and **Rate** call `BatchService.start`, which creates the batch row and queues one job of a new kind `batch`. The handler calls `BatchRunner`. The old kinds `ingest` and `rate` stay registered until the graph is proven, so jobs queued before the change still run.

## Settings: `analysis_concurrency`
One new field in **API Management**: "CVs analyzed at the same time", whole number 1 to 32 *(call)*, first-start default from `ANALYSIS_CONCURRENCY` in `.env`, default 2 *(call; a local Ollama usually gains nothing above 2 or 3)*. It follows the Settings rules: draft, **Reload settings**, snapshot, live value. `BatchRunner.start` reads it and passes it to `run_config` as `max_concurrency`; a running batch keeps its value. It limits CVs at once, not workers: 100 CVs with 5 means 5 run and the rest wait. `LiveValues`, `LiveView`, the Settings field list, `.env.example` and the settings design gain the field.

## Compare page
- Route: `GET /requirements/{requirement_id}/compare?people=<id>&people=<id>`. On the results screen each candidate gets a tick box and a **Compare selected** button, enabled for 2 to 5 ticks.
- For that requirement it shows a header per candidate (name, combined score, criteria met, criteria not checked, best CV), then a table with one row per criterion (must-have first) and one cell per candidate with the verdict (met, partial, not met, not checked) and its supporting quote, opened on click. Two summary rows: criteria only this candidate meets, and criteria nobody in the group meets.
- Data is only what is stored (`RatingService.evaluate` and the stored ratings). Opening the page never calls the model. A candidate with unchecked criteria is marked as such, not shown as failing them.
- It repeats the existing note that scores assist a person's decision, adds no ranking beyond the existing score order, and shows nothing about age, gender, nationality or employment gaps.
- Built on the reusable table base and a new `compare_matrix` template with its own CSS file; a presenter in `presenters/` prepares the rows, like `matches.py`.

## Tests
Kit (fake nodes, no model), each file on its own: `failure_code` and `is_transient`; `TRANSIENT` retries 3 times and not on a lasting error; `collect` never overwrites; `isolated` turns a failure into an outcome and skips later steps; `dispatch` gives one `Send` per item; `gate` stops a paused run and lets an unpaused one through; `BatchRunner` start, pause, resume and retry failed. Graph: one CV gives one worker, four give four; each worker receives only its own CV; `close` waits for all; one failing CV leaves the rest done and the batch `partial`; a transient error is retried then succeeds; a restarted batch skips finished CVs and steps; the most running at once never exceeds the setting; a deleted CV mid-batch is skipped; pause then resume finishes the batch. Existing tests of `guarded` and `RateJob` still pass after they call `failure_code`. Settings: the new field's limits, draft, reload and live value. Compare: 2 to 5 candidates, wrong counts refused, unchecked marked, no model call, unknown candidate ignored. A migration test for `analysis_batch`; the text-column test covers it. README updated.

## Left to the builder
File and step names inside the kit; the pauses between retries; how the checkpointer connection is opened inside each Celery job's own event loop; the Compare layout; the wording of the batch status.

## Check before building (first task of the plan, a throwaway test)
The LangGraph page on `Send` shows the fan-out and the reducer but does not cover what this design relies on. Prove each with a small fake graph before building on it:
1. `max_concurrency` in the run configuration limits how many `Send` workers run at once.
2. A worker that returns a failed outcome lets `close` still run.
3. Starting the same `thread_id` again after an interruption skips workers that finished.
4. `interrupt()` in several parallel workers stops the run, and one `Command(resume=...)` continues all of them.
If one does not hold, the design changes (for example, a semaphore inside the worker for the limit, or checking the pause flag between steps without `interrupt()`), and I will come back before building.

## My calls to check
1. LangGraph only; no LangChain package, because nothing here needs it and the model protocols already cover Ollama and the gateway.
2. `analysis_concurrency` is one global value, default 2, range 1 to 32, in the API section.
3. The Compare page is built from stored ratings only, with no model-written summary.
4. Compare takes 2 to 5 people for one requirement, not across requirements.
5. Checkpoint tables are created by the library's own `setup()`, run once in the `migrate` service after Alembic, so web and worker never create tables.
6. The Celery worker stays at `--concurrency=1`: one batch runs at a time and the parallelism is inside it. A long batch therefore delays other job kinds, including interview question generation. Raising the worker to 2 is the remedy if that hurts.
7. Retry is limited to the three transient codes (`model_timeout`, `model_unreachable`, `model_rate_limited`), 3 tries.
8. The `ingest` and `rate` job kinds stay until the graph is proven, then are removed in a later change.
9. Pause stops a batch before its next step; it cannot cancel a model call already running.
10. Nothing restarts a paused or interrupted batch by itself; only a click on Resume does (revision 3).
11. The shared kit lives in `ai_kit` because it already holds jobs, errors and the model protocols; the batch status partial lives in `ui_kit`.

## Built differently from this design (revision 4)
- **One node per CV, not one node per step.** A `Send` worker's later edges deliver the parent's state, so a per-CV chain of nodes would need a subgraph. A CV's worker is one node that runs its steps in order through `ai_kit.graph.pipeline`, each step wrapped with the pause gate and `isolated`. Each step does nothing when its result is already stored, so a restart skips finished steps; the checkpoint is per CV.
- **Retries are made by `isolated`, not by LangGraph's `RetryPolicy`.** The spike showed an exhausted policy aborts the run and cancels the other workers. `TRANSIENT` still defines the tries and pauses once, and `isolated` follows it (2 s, then 6 s; no jitter).
- **No `validate` or `close` nodes.** A worker skips a CV that was deleted, and `BatchRunner` closes the batch after the graph returns, which happens only when every worker has returned.
- **Ingest order** is begin, read the PDF, extract details, embed, resolve the person. Extraction runs before embedding so that a CV that reads nothing leaves no vectors, as before.
- **Resume** clears the paused flag and queues the batch job (it does not run the graph inside the request). After a restart, with several pauses pending, the runner resumes each pending pause by its own id (a single `resume=True` is refused by LangGraph). Resume also continues a batch left running for over an hour.
- `start_analyze` returns how many CVs it started and `start_rate` returns pairs and CVs, the shapes of the methods they wrap. `ResumeService.analyze` and `RatingService.choose` take an optional `start` hook; by default they queue the old per-CV `ingest` and `rate` jobs, which stay registered.
- The Requirements screen shows the newest rating batch, whichever requirement it was for, because a rating batch does not record its requirements.
- A shared `verdict_badge` component was extracted from `match_row`, and the compare picker is its own `compare_bar` component; quotes open with `<details>`, so `compare_matrix` has no script.
- `BatchService`, `AnalysisBatch` and its repository live in `resume_builder/batches/`; `BatchRepository` stands alone instead of extending the shared repository, because its `get` and `change` take a batch id only.
- The analysis concurrency setting is read through `settings.analysis_concurrency` when a batch starts or continues.
- **Found in the final review and fixed:** Pause sets only the paused flag, and the status becomes `paused` when the run has really stopped (so a Resume pressed while steps finish cannot be lost or start a second run); the screen shows *Pausing after the current steps* meanwhile. Each finished CV is counted as it finishes (`BatchRepository.bump`, through the pipeline's `on_outcome`), which also refreshes `updated_at`, so progress shows during a run and the one-hour "lost worker" rule counts from the last CV finished. A run that breaks outside a worker marks every unfinished CV failed, so Retry failed is offered. Retry failed sets the batch `pending` when it queues the job, so a second click queues nothing, and queues a rating batch's failed pairs again first. A `back` address with a backslash or a control character is refused.
