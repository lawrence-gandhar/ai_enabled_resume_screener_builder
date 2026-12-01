# Stored Ratings Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Each CV is read once and rated once in the background; every person shows a score per CV and a combined score for every requirement.

**Architecture:** A saved answer per CV and criterion is the only source of verdicts. Pure code turns answers and stored skills into per-CV and combined scores; a `rate` job asks the model only for unanswered criteria.

**Tech Stack:** Python 3.12, Litestar, HTMX, Jinja, SQLAlchemy async, Alembic, PostgreSQL (SQLite in tests), Celery, Ollama, pytest.

**Spec:** `docs/resume_builder/design.md` (sections Upload and reading, Matching, Data). Replaces Stage 3 of `2026-11-30-people-profiles.md`.

Paths starting `rb/` mean `application/app/modules/resume_builder/`. Paths starting `tests/` mean `application/tests/resume_builder/`.
Run tests with `. .venv/bin/activate && (cd shared/ui_kit && pytest -q) && (cd application && pytest -q)`.

## Global Constraints

- Modules never import each other; module code imports only `app.module` and its own package from `app`.
- Components live in `shared/ui_kit/ui_kit/components/<name>/` with their own `.html` and `.css`; keep `NAMES` in `shared/ui_kit/tests/test_components.py` current. Desktop only. No inline scripts, `hx-on` or event filters (CSP).
- DRY, SOLID, one responsibility per file. No file in `rb/` over about 200 lines.
- Logs and audit entries never contain CV text, prompts or profile values beyond a person's name and a filename.
- The model never adds facts: every quote is checked with `evidence.quote_found`.
- Score: must weight 3, nice 1; met 1, partial 0.5, not met 0, not checked 0; `score = 1 + round(9 × fraction)`. Pass score 1-10, default 7.
- Rating never opens the PDF and never sends `resume.text` to the model.
- Every state-changing action is a POST with CSRF, guarded by a permission, and audited.
- Migrations run on PostgreSQL and SQLite (`op.batch_alter_table` for column changes). The seeder stays empty.

## Review Focus

1. A requirement saved while a CV is being rated: its new criteria are still rated (Task 4).
2. The same criterion as must-have and nice-to-have, or spelled two ways: asked once, scored in both places (Task 4).
3. The model leaves a criterion out of its reply: nothing permanent is saved for it (Task 4).
4. A CV, person or requirement deleted while its job runs: nothing is written back (Task 4).
5. The results page refreshes while a row is open: the row stays open (Task 5).

---

### Task 1: Read once

**Files:** Modify `rb/models.py`, `rb/errors.py`, `rb/resumes/service.py`, `rb/resumes/ingest.py`, `rb/people/service.py`, `rb/presenters/people.py`, `rb/web/__init__.py`, `rb/web/people.py`. Test `tests/test_services.py`, `test_people_service.py`, `test_web.py`.

**Interfaces — Produces:**
- `Resume.is_read -> bool`: `status == "ready" and extracted is not None`.
- Error `already_read`: "This CV has already been read. To read it again, delete it and upload the file."

- [ ] **Step 1: Failing tests**
  - `test_a_read_cv_is_not_read_again`: after `ingest`, `resumes.retry` raises `Rejected("already_read")`; `run_job("ingest", id)` adds nothing to `world.model.prompts` and leaves status `ready`.
  - `test_skills_are_offered_only_for_unread_cvs`: `/people` has no `hx-post="/people/{id}/read"` for a read CV; after setting `extracted=None` it does; posting for a fully read person returns "already been read".
  - Person page shows no "Read again".
- [ ] **Step 2:** Run; expect FAIL.
- [ ] **Step 3: Implement.** `retry` raises `already_read` before the busy check. `IngestJob.run` returns before `guarded` when the row `is_read`. `read_cvs` queues only unread, idle CVs (`already_read` if none unread). Offer the list action for people with an unread CV and none busy; `_file_actions` offers "Try again" only when not read and not busy. Notice `reading` becomes "The CV is being read."
- [ ] **Step 4:** Rewrite the existing re-read tests to start from an unread CV (`extracted=None`); run all; expect PASS.
- [ ] **Step 5:** Commit `feat: read each CV once`.

### Task 2: Criterion keys, CV text and verdicts

**Files:** Create `rb/matching/criteria.py`, `cv_text.py`, `database.py`, `tests/test_rating_rules.py`. Modify `rb/people/keys.py`, `rb/matching/scoring.py`, `service.py` (import `criteria_of`).

**Interfaces — Produces:**
- `keys.criterion_key(text: str) -> str`: SHA-256 hex of the text normalised as `skill_key`, except a "." between two digits is kept.
- `criteria.criteria_of(requirement) -> list[dict]` (`{"kind", "text"}`), moved from `service.py`; years text "At least N years of work experience".
- `scoring.VALUES` gains `"not_checked": 0.0`.
- `cv_text.render(found: Extraction, name: str) -> str`: headline, summary and every item, one fact per line (`Skill: Python (5 years)`, `Experience: title, employer, start to end`, each highlight on its own line, then education, certifications, projects, sections), passed through `redaction.redact(text, name)`. No name, email, phone, location or links.
- `database.cv_verdicts(criteria, skills: list[str], answers: dict[str, object]) -> list[Verdict]`: matching skill → `met` with `quote=skill`; else the answer under `criterion_key` (has `.verdict`, `.quote`); else `not_checked`. `criterion` and `kind` come from the criteria, in order.
- `database.combine(criteria, per_cv: list[list[Verdict]], profile_skills: list[str]) -> tuple[list[Verdict], int]`: per criterion a profile skill is `met`; else the best by `met > partial > not_checked > not_met`. The int counts criteria that are `not_checked`.

- [ ] **Step 1: Failing tests**
  - `criterion_key("REST APIs") == criterion_key("rest-apis")`; `"2.5 years" != "25 years"`; `"C" != "C++" != "C#"`.
  - "Java" is `not_checked` with skills `["JavaScript"]`; "react js" is `met` with `["React.js"]`.
  - `combine`: not_met + met → met with that quote; not_met + not_checked → not_checked, count 1; not_met + not_met → not_met, count 0.
  - `render` contains "Skill: Python" and the highlight; no name, email or phone.
  - `criteria_of` years text.
- [ ] **Step 2-4:** FAIL, implement, PASS.
- [ ] **Step 5:** Commit `feat: rules for rating a stored CV`.

### Task 3: Tables, migration and data access

**Files:** Create `rb/matching/models.py`, `repository.py`, `application/migrations/versions/0005_ratings.py`, `tests/test_rating_repository.py`. Modify `rb/models.py` (register tables, `Requirement.pass_score`), `rb/requirements/service.py`, `rb/presenters/requirements.py`, `rb/repository.py`, `rb/people/repository.py`, `tests/test_migrations.py`.

**Interfaces — Produces:**
- `CriterionAnswer(id, resume_id, key String(64), text, verdict, quote, created_at)`, unique `(resume_id, key)`.
- `Rating(id, requirement_id, person_id, resume_id nullable, score, met, unchecked)`; `resume_id` NULL is the combined row.
- `RatingState(id = resume id, status, error_code, created_at, updated_at)`.
- All foreign keys cascade; `delete_resume`, `delete_requirement` and `PeopleRepository.delete` also delete these rows explicitly (SQLite). `delete_requirement` keeps answers.
- `RatingRepository(sessions)`: `answers(resume_ids) -> dict[str, dict[str, CriterionAnswer]]`; `save_answers(resume_id, rows) -> bool` (replaces same key; False if the CV is gone); `replace_ratings(requirement_id, person_id, rows)` (writes nothing if either is gone); `delete_ratings(person_id)`; `ratings(requirement_id)`; `person_ratings(person_id)`; `ensure_state(resume_id) -> RatingState`; `states(resume_ids) -> dict[str, RatingState]`.
- `parse` returns `pass_score` (blank or missing → 7; error "Enter a whole number from 1 to 10."); requirement form field "Pass score" and a table column.

- [ ] **Step 1: Failing tests:** answers saved twice keep one row; deleting a CV removes its answers, state and rating; deleting a requirement removes ratings and keeps answers; saving for a deleted CV returns False; pass score `""` → 7, `"11"` → field error; migrated tables match the models (existing test) and an old requirement gets 7.
- [ ] **Step 2-4:** FAIL, implement, PASS. Migration `0005` adds the three tables and the column.
- [ ] **Step 5:** Commit `feat: store answers and ratings`.

### Task 4: Rating service, job and triggers

**Files:** Create `rb/matching/ratings.py`, `rate_job.py`, `tests/test_ratings.py`. Modify `rb/matching/judge.py`, `rb/people/profile.py`, `rb/requirements/service.py`, `rb/container.py`, `tests/replies.py`.

**Interfaces — Consumes:** Tasks 2 and 3, `jobs.guarded`, `jobs.submit`, `jobs.is_busy`.

**Produces:**
- `Judge.assess` returns `not_checked` for a criterion missing from the reply (today: `not_met`). `replies.reply` answers every numbered criterion.
- `CvRating(resume, verdicts, score, unchecked)`, `PersonRating(person_id, cvs: list[CvRating] newest first, verdicts, score, unchecked)`.
- `RatingService(repository, ratings, people, queue, audit)`:
  - `evaluate(requirement, person_id) -> PersonRating | None` (None without a read CV; profile skills are the visible ones)
  - `refresh_person(person_id)`, `refresh_requirement(requirement_id)`: store one row per CV and one combined
  - `missing(resume) -> list[dict]`: unanswered, not skill-matched criteria over all requirements, one per key
  - `enqueue(resume_ids) -> int`: those with something missing; skip one whose state is freshly `queued`
  - `person_changed(person_id)`: refresh, then enqueue their read CVs
  - `requirement_changed(requirement_id)`: refresh, then enqueue all read CVs, best combined score first
  - `rate_now(actor) -> int`: enqueue all; audit `match.start`
- `RateJob(repository, ratings, service, judge, text_limit).run(resume_id)`; job kind `"rate"`.
- `ProfileBuilder(repository, on_change=None)` awaits `on_change(person_id)` after `apply_profile`. `RequirementService(repository, audit, on_change=None)` awaits `on_change(id)` after create and update.

Job algorithm, inside `guarded(repository, RatingState, resume_id, "rate", work)`, and only for a CV that exists and `is_read`:

```
tried = set()
loop:
    todo = first 8 of missing(resume) whose key is not in tried; stop if none
    verdicts = assess todo against cv_text (over text_limit: chunking.split(text, text_limit, 200),
               keep the best verdict per criterion)
    tried += keys of todo
    save every verdict except not_checked; return if the CV is gone
    touch the state's updated_at; refresh_person
raise ModelError("model_bad_reply") if any tried criterion is still missing
state -> ready
```

- [ ] **Step 1: Failing tests**
  - Upload then requirement: jobs run, each CV has a rating row and the person a combined row.
  - Two CVs, one supporting Python and one SQL: CV scores differ, combined is 10.
  - Running `rate` again makes zero model calls.
  - A second requirement sharing all criteria: zero calls, ratings exist immediately after `create`, no job queued.
  - A new CV for a person: only that CV's text is judged.
  - Deleting a CV recomputes combined with no calls.
  - Review Focus 2: "Python" must and "python" nice → one numbered line, both scored.
  - Review Focus 1: a fake model that creates a requirement during its first call → its criterion is answered by the end.
  - Review Focus 3: reply omitting criterion 2 → one answer saved, state `failed`/`model_bad_reply`; a working model plus `rate_now` completes it.
  - Review Focus 4: delete the CV, person or requirement during the model call → no rows for it.
  - Outage: state `failed`/`model_unreachable`, earlier answers kept; queue outage → `queue_unavailable`.
  - Prompts contain no name or email.
- [ ] **Step 2-4:** FAIL, implement, PASS (old match tests must still pass; give any fake reply they use every criterion).
- [ ] **Step 5:** Commit `feat: rate every CV in the background`.

### Task 5: Results from stored ratings

**Files:** Create components `match_row` (`.html`, `.css`, `.js`), `rb/presenters/matches.py`. Rewrite `rb/matching/service.py`, `rb/web/matches.py`, `templates/matches.html`, `results_region.html`. Delete component `score_card`. Modify `rb/models.py` and `0005` (drop `match_run`, `match_result`), `rb/repository.py`, `rb/resumes/vectors.py` (remove `similarities`, `closest`), `rb/settings.py`, `compose.yaml`, `.env.example` (remove `SHORTLIST_SIZE`), `rb/container.py`, `rb/__init__.py` (`match.start` → "Started rating"), `rb/errors.py` (remove `no_resumes`), `tests/fakes.py`, `test_services.py`, `test_web.py`, `test_pgvector.py`, `test_components.py`.

**Interfaces — Produces:**
- `CvResult(resume_id, filename, score, unchecked, recommended, verdicts)`; `Candidate(person_id, name, score, met, unchecked, verdicts, cvs)`.
- `ResultsView(meets, below, pass_score, polling, unrated, failure)`.
- `MatchService(repository, ratings_repository, rating_service, requirements)`: `view(requirement_id) -> ResultsView`, `rate(actor) -> int`. Order and score come from stored rows (score desc, met desc, name); verdicts from `evaluate`. `meets` is `score >= pass_score` read now. Recommended: highest CV score, newest on a tie. `polling`: any state busy. `unrated`: not polling and some read CV has something missing. `failure`: message of a failed state when `unrated`.
- Routes: `GET /requirements/{id}/matches`, `GET .../results`, `POST .../rate` (replaces `/match`), `POST .../cv/{resume_id}` unchanged.
- `match_row(candidate, rank)`: `<details id="match-{person_id}">`; summary with name, "Combined N / 10" (plus "provisional"), chips `✓ Met`, `~ Partial`, `✗ Not met`, `? Not checked`; inside, verdicts with quotes and one nested `<details id="cv-{resume_id}">` per CV with filename, score, "Recommended", its verdicts, **Create CV** (or **View CV**) and **Download** (`/people/{person}/files/{resume}`). `match_row.js` remembers open ids on `htmx:beforeSwap` and reopens them on `htmx:afterSettle`.
- Page: cards `Meets requirement (n)` and `Below pass score (n)`, pass score shown, decision disclaimer kept, **Rate now** only when `unrated`, empty state "No one rated yet", polling every 5s while `polling` with the lists visible.

- [ ] **Step 1: Failing tests:** component shows all four words, both nested ids and "Recommended"; twelve people all appear; changing pass score 7 → 3 moves a person with no job queued; results appear for a new matching requirement with no job run; Rate now absent when complete, present after an outage, and `/rate` needs CSRF; `/match` is 404; the script is linked by the layout.
- [ ] **Step 2-4:** Replace the shortlist, top-three and match-run tests; FAIL, implement, PASS. Run `TEST_PGVECTOR_URL` test against a throwaway database.
- [ ] **Step 5:** Commit `feat: show per-CV and combined ratings`.

### Task 6: Person ratings, documentation and live check

**Files:** Modify `rb/matching/service.py`, `rb/web/people.py`, `rb/presenters/matches.py`, `templates/person.html`, `README.md`, `system_designs/resume_builder/data_flow.drawio`, `docs/resume_builder/design.md` (status), `tests/test_web.py`.

**Interfaces — Produces:** `MatchService.for_person(person_id) -> list[tuple[Requirement, list[Rating]]]`; a "Ratings" card on the person page: requirement (linked to its matches), combined score, each filename with its score.

- [ ] **Step 1: Failing test:** person page lists the requirement, "Combined" and each filename with a score.
- [ ] **Step 2-4:** FAIL, implement, PASS. Update README steps (no "Find matches") and the data flow to upload → read once → rate → results.
- [ ] **Step 5:** Commit `feat: ratings on the person page`.
- [ ] **Step 6: Live check.** Back up the database (`docker compose exec -T postgres pg_dump -U postgres resume_screener > <scratchpad>/before-0005.sql`), then `docker compose up -d --build` (the migration drops old match results, so confirm with the owner first). Press **Rate now**, wait, add a requirement sharing criteria, and check `docker compose logs worker`: only new criteria reach `/api/chat`, no ingest job runs. Report timings and anything not verified.
