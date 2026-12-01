# Manual Analyze and Chosen-Pair Rating Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The model runs only when the admin clicks, and rates only the pairs of CV and requirement the admin chose.

**Architecture:** Upload stores the file; **Analyze** queues the existing ingest job. A `rating_state` row becomes the chosen pair (requirement, CV); ratings exist only for chosen pairs. Choosing lists are ordered from skills and saved answers without scoring or model calls.

**Tech Stack:** Python 3.12, Litestar, HTMX, Jinja, SQLAlchemy async, Alembic, PostgreSQL (SQLite in tests), Celery, pytest.

**Spec:** `docs/resume_builder/design.md` (revision 3)

## Global Constraints

- Paths without a prefix are under `application/app/modules/resume_builder/`; tests under `application/tests/resume_builder/`.
- Only **Analyze**, **Rate selected** and **Rate again** may queue model work. Upload, saving a requirement, deleting and removing never do.
- A pair with no `rating_state` row has no `rating` rows and is not listed or shown as fitting. Deleting a CV or requirement deletes its pairs.
- Combined score: best answer from the CVs chosen for that requirement, plus visible profile skills with origin `ba`.
- Suggestions show met criteria and how many would be asked, never a score.
- 25 rows per page; five fit badges per person on People, then "+N more".
- CSP is strict and HTMX runs with `allowEval` false: no inline scripts, no `hx-on`, no event filters. Behaviour goes in a component's `.js` file.
- Shared components in `shared/ui_kit`, one folder with its own HTML and CSS each. Files stay under about 200 lines. No CV text in logs or audit.
- New routes keep CSRF protection and the module's permission guards: rating routes need `RUN_MATCHES`, analyzing needs `MANAGE_PEOPLE`.
- Test command, from the repository root: `. .venv/bin/activate && (cd shared/ui_kit && pytest -q) && (cd application && pytest -q)`.
- Commit messages end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.

## Review Focus

1. Ticks in a choosing list while ratings are running: the page refresh must not clear them (Task 2).
2. **Rate selected** pressed twice, or pressed again while a job runs: no criterion is asked twice and every chosen pair ends rated or failed (Task 2).
3. Nothing ticked, or a ticked CV or requirement since deleted or not analyzed: a clear message, nothing queued for it, the others proceed (Tasks 1 and 2).
4. A CV not chosen for a requirement, although its skills match: it never appears there and adds nothing to the person's combined score (Task 2).
5. A requirement edited after rating: scores turn provisional with **Rate again**, and the model is not called (Task 2).

## Before Task 1

The skill and fit badge changes are in the working tree, uncommitted. Commit them as `feat: show skills and fitting requirements as badges`. The branch is `feature/people-profiles`.

---

### Task 1: Analyze on demand

**Files:**
- Create: `shared/ui_kit/ui_kit/components/pick_list/{pick_list.html,pick_list.css,pick_list.js}`
- Modify: `shared/ui_kit/ui_kit/{models.py,__init__.py}`, `shared/ui_kit/tests/test_components.py`
- Modify: `resumes/service.py`, `people/service.py`, `presenters/people.py`, `web/people.py`, `web/__init__.py`, `templates/{people.html,people_region.html,person.html}`, `errors.py`, `__init__.py`
- Test: `test_services.py`, `test_people_service.py`, `test_web.py`

**Interfaces:**
- Produces, in `ui_kit`:
  - `PickRow(value: str, title: str, detail: str = "", badges: Sequence[Badge] = ())`
  - `PickList(id: str, action: str, rows: Sequence[PickRow], button: str, empty: str = "", all_button: str = "")`
  - `pick_list(data)`: a `<form hx-post=action>` with one checkbox named `ids` per row, a **Select all** checkbox (`pick_list.js`, delegated `change` listener), a submit button, and when `all_button` is set a second submit named `all` with value `1`.
- Produces: `ResumeService.analyze(actor: str, resume_ids: list[str]) -> int`. Queues `ingest` for each CV that exists, is not read and is not busy; returns how many. Audit `resume.analyze` ("Analyzed CV").
- Uploaded files get status `new`, shown as the badge **Not analyzed**.
- Removed: `ResumeService.retry`, `PeopleService.read_cvs`, routes `/people/{id}/read` and `/people/files/{id}/retry`, error `no_files`.
- Route: `POST /people/analyze`, form values `ids` (repeated) or `all=1`, optional `back` = a person ID.

- [ ] **Step 1: Write the failing tests**

```python
# test_components.py: add "pick_list" to NAMES
def test_pick_list_posts_the_ticked_values():
    data = PickList("p", "/go", [PickRow("a1", "<b>cv</b>", "detail", [Badge("Python")])], "Go", all_button="All")
    html = render(use("pick_list") + "{{ pick_list(d) }}", d=data)
    assert 'hx-post="/go"' in html and 'name="ids" value="a1"' in html and 'name="all" value="1"' in html
    assert "&lt;b&gt;cv" in html and "Python" in html

# test_services.py
def test_upload_waits_for_analyze(run, world):
    async def scenario(s):
        resume = await s.resumes.upload("admin", "a.pdf", pdf(*PYTHON_CV))
        return resume.status, list(world.queue.jobs)
    assert run(scenario) == ("new", [])

def test_analyze_queues_only_cvs_that_need_it(run, world):
    # one new CV, one already read, one already queued, one unknown ID
    assert run(scenario) == (1, [("ingest", new_id)])
```

Web tests in `test_web.py`:
- `test_uploads_are_listed_as_not_analyzed`: after upload the People page contains `Not analyzed`, `Analyze selected`, `Analyze all`; no `every 3s`; `world.queue.jobs == []`.
- `test_analyze_selected_and_all`: posting `ids` of one file queues one job; posting `all=1` queues the rest; queued files show `every 3s`.
- `test_analyze_with_nothing_chosen`: response contains `Tick at least one CV.` and no job; an unknown ID beside a real one queues the real one.
- `test_analyze_needs_csrf_and_login`: 403 without the token, 303 when logged out.
- The person page of a failed CV offers `Analyze`; an analyzed CV offers none.

- [ ] **Step 2: Run them and see them fail** (`PickList` missing; upload status is `queued`).
- [ ] **Step 3: Implement.** `_dashboard` and `uploads_table` keep working: the People screen's **CVs not analyzed** card is a `pick_list` of files that are `new` or `failed` (failure message as `detail`), plus the existing table of queued and processing files. `retry` callers become `analyze`. Change the test helpers `ingest` (`test_services.py`), `ready_resume` (`test_web.py`) and `upload` (`test_ratings.py`) to call `analyze` before running jobs.
- [ ] **Step 4: Run the test command.** Expected: all pass.
- [ ] **Step 5: Commit** `feat: analyze CVs only when asked`

---

### Task 2: Rate chosen pairs, from a requirement

**Files:**
- Create: `application/migrations/versions/0006_chosen_pairs.py`, `matching/suggestions.py`
- Modify: `matching/{models,repository,ratings,rate_job,service}.py`, `repository.py`, `people/repository.py`, `container.py`, `requirements/service.py`, `presenters/matches.py`, `web/{matches,people}.py`, `web/__init__.py`, `templates/{matches.html,results_region.html}`, `errors.py`, `__init__.py`
- Test: `test_ratings.py`, `test_rating_repository.py`, `test_web.py`, `test_pg_ratings.py`, `test_migrations.py`

**Interfaces:**
- `RatingState` is the chosen pair: `id`, `requirement_id`, `resume_id` (both cascade, unique together), `status` (`queued`, `processing`, `ready`, `failed`), `error_code`, `created_at`, `updated_at`.
- Migration `0006`: delete all `rating` rows, drop and recreate `rating_state`; downgrade restores the `0005` shape, empty. `criterion_answer` is untouched.
- `RatingRepository`:
  - `select(requirement_id, resume_id) -> RatingState | None` (made or reused; None if either is gone)
  - `pairs(*, requirement_id=None, resume_ids=None) -> list[RatingState]`
  - `mark(state_ids: list[str], status: str, error_code: str = "") -> None` (updates only existing rows, touches `updated_at`)
  - `unselect(requirement_id, resume_id) -> None`
  - `answers`, `save_answers`, `replace_ratings`, `ratings`, `person_ratings`, `all_ratings`, `delete_ratings` unchanged. `ensure_state` and `states` removed.
- `RatingService`:
  - `evaluate(requirement, person_id) -> PersonRating | None`: only read CVs chosen for it.
  - `refresh_person(person_id)`: recompute every requirement the person has chosen pairs or ratings for. `refresh_requirement(requirement_id)`: the same for every such person.
  - `missing(resume, requirements: list[Requirement]) -> list[dict]`, one criterion per key.
  - `choose(actor, wanted: list[tuple[str, str]]) -> tuple[int, int]` as (pairs accepted, CVs queued). Pairs whose requirement or analyzed CV is gone are skipped. Scores are written at once. A pair with nothing missing becomes `ready`. One `rate` job per CV, none if another pair of that CV is already `queued` and busy. A failed submit marks that CV's queued pairs `failed`/`queue_unavailable`. Audit `match.start`.
  - `remove(actor, requirement_id, resume_id)`: audit `match.remove` ("Removed from matches").
  - Removed: `enqueue`, `person_changed`, `requirement_changed`, `rate_now`. `ProfileBuilder` gets `refresh_person`, `RequirementService` gets `refresh_requirement` as `on_change`.
- `RateJob.run(resume_id)`: until nothing is left to try, re-read the CV's `queued` and `processing` pairs, mark them `processing`, ask up to 8 untried missing criteria of those requirements, save, `refresh_person`. Then each pair seen in the last round is `ready`, or `failed`/`model_bad_reply` if a tried criterion is still missing. On `Rejected` or `ModelError` every processing pair of the CV becomes `failed` with that code, except pairs with nothing missing; other errors give `internal_error` and log only the error type.
- `matching/suggestions.py`: `Suggestion(value: str, title: str, detail: str, met: list[str], to_ask: int)` and `cvs_for(requirement, resumes, answers, names) -> list[Suggestion]`, pure, ordered by weighted score of known verdicts (not exposed), then newest. A CV already chosen and fully rated is left out.
- `MatchService.view(requirement_id) -> ResultsView(meets, below, unfinished, pass_score, version, polling)`, where `unfinished: list[Unfinished(resume_id, filename, person_name, status, failure)]` holds chosen pairs that are not `ready` or have unchecked criteria. `version` covers requirement, rating IDs and pairs. `MatchService.choices(requirement_id, query="") -> list[Suggestion]`. `rate` removed. `rating_busy(resume_ids)` reads `pairs`.
- Routes under `/requirements/{requirement_id}`: `GET /matches?q=`; `GET /results?seen=`; `POST /rate` (form `ids` = CV IDs; **Rate again** posts one) then `HX-Redirect` to `/matches?notice=rating`; `POST /remove/{resume_id}` returns the results region.
- Template: the choosing `pick_list` sits in `matches.html` **outside** `#results-region`.

- [ ] **Step 1: Write the failing tests** in `test_ratings.py`, with a helper `choose(s, world, requirement, *resumes, run_jobs=True)`:

```python
def test_saving_and_analyzing_choose_nothing(...):
    # upload + analyze a Python CV, save a Python requirement
    assert found == {} and brain.judged == [] and world.queue.jobs == []

def test_only_chosen_cvs_are_scored_and_combined(...):
    # cv "dev" proves "Builds APIs"; cv "hr" of the same person lists skill "Python"
    # requirement must_have "Builds APIs\nPython"; choose only dev
    assert set(found) == {dev.id, None} and found[None] == found[dev.id] == 6

def test_one_cv_for_several_requirements_asks_a_shared_criterion_once(...):
    assert sum(asked.count("Builds APIs") for asked, _ in brain.judged) == 1 and queued_cvs == 1

def test_choosing_twice_queues_one_job_and_asks_once(...):
    assert [j for j in world.queue.jobs] == [("rate", cv.id)] and len(brain.judged) == 1

def test_a_pair_chosen_while_a_job_runs_is_rated(...):
    assert all(state.status == "ready" for state in pairs)

def test_unknown_or_unanalyzed_choices_are_skipped(...):
    assert run(scenario) == (1, 1)  # one good pair among a deleted CV, a new CV and an unknown requirement

def test_editing_a_requirement_makes_scores_provisional_without_the_model(...):
    assert combined.unchecked == 1 and len(world.model.prompts) == calls and world.queue.jobs == []

def test_a_model_outage_fails_the_pair_and_rate_again_recovers(...):
    assert first.status == "failed" and first.error_code == "model_unreachable" and second.status == "ready"

def test_removing_a_pair_clears_its_score_and_keeps_answers(...):
    assert found == {} and len(answers) == 1
```

Also keep, rewritten to choose pairs first: the model sees no name or email; a criterion the model skips is not saved and fails the pair; deleting a CV, person or requirement during a job is safe; a deleted CV's removal recomputes the combined score. `test_pg_ratings.py` seeds a chosen pair. `test_migrations.py` asserts `0006` clears ratings, keeps answers and downgrades. A suggestions test: a CV with the skill is listed before one without, with `met == ["Python"]` and `to_ask` counting the rest.

Web tests:
- `test_matches_offer_cvs_to_choose_without_scores`: page has `Choose CVs`, `Rate selected`, the file name and a `Python` badge, no `/ 10`, no job.
- `test_choosing_list_is_outside_the_polled_region`: `page.index('id="choose-cvs"')` is not between the opening of `#results-region` and its end; the `/results` response lacks `choose-cvs`.
- `test_rate_selected_then_remove`: scores appear for the chosen CV only; **Remove** empties the results; both need CSRF.
- `test_rate_with_nothing_ticked`: message `Tick at least one CV.`, no job.
- The 204 poll test keeps passing.

- [ ] **Step 2: Run them and see them fail.**
- [ ] **Step 3: Implement.** Split `RatingService` if it passes about 200 lines: choosing and removing go to `matching/choosing.py`, keeping the names above on `Services.ratings`. `suggestions.py` reuses `cv_verdicts` and `score`.
- [ ] **Step 4: Run the test command.** Expected: all pass. Then on a throwaway PostgreSQL (`docker run -d --rm --name rs-throwaway -e POSTGRES_PASSWORD=throwaway -p 127.0.0.1:55432:5432 pgvector/pgvector:pg16`, URL `postgresql+psycopg://postgres:throwaway@127.0.0.1:55432/postgres`): `alembic upgrade head`, `downgrade 0005`, `upgrade head`, then `TEST_PGVECTOR_URL=… pytest -q tests/resume_builder/test_pg_ratings.py tests/resume_builder/test_pgvector.py`. Expected: pass. `docker stop rs-throwaway`.
- [ ] **Step 5: Commit** `feat: rate only the CVs chosen for a requirement`

---

### Task 3: Choose requirements for a CV

**Files:**
- Create: `templates/choose.html`
- Modify: `matching/{suggestions,service}.py`, `presenters/{people,matches}.py`, `web/{matches,people}.py`, `web/__init__.py`
- Test: `test_ratings.py`, `test_web.py`

**Interfaces:**
- Consumes: `RatingService.choose`, `Suggestion`, `PickList`.
- `suggestions.requirements_for(resume, requirements, answers) -> list[Suggestion]`, same ordering rule; fully rated chosen pairs left out.
- `MatchService.choices_for_cv(resume_id, query="") -> list[Suggestion]`, reading requirements and answers once each.
- Routes (permission `RUN_MATCHES`): `GET /people/{person_id}/cv/{resume_id}/choose?q=` and `POST` on the same path (form `ids` = requirement IDs), redirecting to `/people/{person_id}?notice=rating`. A CV not belonging to the person, or not analyzed, is 404.
- Person page: an analyzed CV's row gets the action **Choose requirements**. Pairs are removed on the requirement's results, which each Ratings row already opens with **Open results**.

- [ ] **Step 1: Write the failing tests**
  - `test_requirements_matching_the_cv_are_suggested_first`: an older Python requirement is listed before a newer unrelated one, with a `Python` badge and no `/ 10`.
  - `test_rate_one_cv_against_several_requirements`: posting two IDs creates two pairs, one `rate` job at most, and both show in the Ratings card; a third requirement does not.
  - `test_choose_page_checks_ownership_and_analysis`: 404 for another person's CV and for a `new` CV; 403 without CSRF; `Tick at least one requirement.` with nothing ticked.
  - `test_search_narrows_the_requirements`.
- [ ] **Step 2: Run them and see them fail** (404 on the route).
- [ ] **Step 3: Implement.** The page does not poll.
- [ ] **Step 4: Run the test command.** Expected: all pass.
- [ ] **Step 5: Commit** `feat: choose requirements for a CV`

---

### Task 4: Paging, fit limits and documents

**Files:**
- Modify: `shared/ui_kit/ui_kit/components/pagination/pagination.html`, `presenters/{matches,requirements}.py`, `web/{matches,people,requirements}.py`, `templates/{requirements,matches,results_region,choose,person}.html`, `README.md`, `docs/resume_builder/design.md` (status line), `system_designs/resume_builder/data_flow.drawio`
- Test: `test_components.py`, `test_web.py`

**Interfaces:**
- `paged(items: list, page: int, base_url: str, size: int = 25) -> tuple[list, Page]` in `web/__init__.py`; page numbers outside the range are clamped.
- `pagination` joins with `&` when `base_url` already holds `?`.
- Paged: requirements (with `?q=` on title), both choosing lists, results (candidates by rank, `meets` before `below`; the results poll keeps `page`), a person's ratings (fitting first).
- `fit_badges` shows five, then a neutral `+N more` badge. `MatchService.for_person` and `view` read requirements and people with one query each, not one per row.

- [ ] **Step 1: Write the failing tests**
  - `test_pagination_keeps_an_existing_query` (ui_kit): `Page(1, 2, "/r?q=a")` renders `href="/r?q=a&amp;page=2"`.
  - `test_requirements_are_paged_and_searched`: 26 requirements show 25 and `Page 1 of 2`; `?q=` on one title shows only it.
  - `test_people_show_five_fits_and_a_count`: seven chosen fitting pairs give five fit badges and `+2 more`.
  - `test_results_page_two_keeps_polling_that_page`: the poll URL holds `page=2`.
  - `test_a_persons_ratings_list_fits_first`.
- [ ] **Step 2: Run them and see them fail.**
- [ ] **Step 3: Implement**, and rewrite the README's usage steps: upload, **Analyze**, choose pairs from either side, **Rate selected**.
- [ ] **Step 4: Run the test command.** Expected: all pass.
- [ ] **Step 5: Commit** `feat: page long lists and document choosing`

---

## After the tasks

Final whole-branch review. Then ask the owner before touching the running app: back up the database, and rebuild with `docker compose up -d --build`. The rebuild clears existing scores; saved analyses and answers stay.
