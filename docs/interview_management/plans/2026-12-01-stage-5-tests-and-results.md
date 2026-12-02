# Stage 5: Tests and Results Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Admin sets up and opens a test, an assigned participant takes it against a timer on the portal and sees their rating at once, and the Admin sees every result.

**Architecture:** An `exams` package in `interview_management`: test settings, and attempts that copy their questions when started, hold their own deadline and are marked on the server. The portal and the Admin pages use the same services.

**Tech Stack:** Python 3.12, Litestar, HTMX, SQLAlchemy, Alembic, pytest, plain JavaScript for the countdown.

**Spec:** [docs/interview_management/design.md](../design.md), stage 5.

## Choices made in this plan

| Choice | Why |
|---|---|
| Question count 1–50 (starts at 10), time limit 1–180 minutes (starts at 30), pass rating a whole number 1–10 | The design gives no limits; the pass rating matches the requirement's pass score |
| Closing a test stops new starts. A test already running continues to its deadline | A candidate is not cut off half way |
| Attempts belong to the participant and requirement, not to the link | Removing and assigning someone again does not give a second try |
| **Allow another attempt** is a button on the latest finished attempt, and allows one more | The design says the Admin can allow another |
| 10 seconds' grace after the deadline | The design says "a few seconds" |
| An attempt finished after its deadline shows **Time ran out** | Tells it apart from one the person submitted |
| Rating is rounded half up to one decimal, and the rounded value is compared with the pass rating | What is shown decides pass or not |
| Deleting a requirement stops a running attempt; it is marked from the saved answers at its deadline | The design says deleting closes the test |
| A **Results** menu page lists every attempt | Results of a deleted requirement must stay reachable |
| Labels such as "A)" written into all four options are removed | Options are shuffled, so the labels would be wrong |

## Global Constraints

- One test per requirement. The Admin sets the number of questions, the time limit for the whole test and the pass rating (starts at the requirement's pass score). A test can be opened only when enough questions are approved. Only approved questions are used.
- Each attempt picks questions at random from the approved set and shuffles questions and options. It stores its own copy of questions, options, answers and marks; later edits or deletions never change a result.
- All questions are on one page; each answer is saved when chosen.
- The server holds the deadline. The browser shows a countdown and submits at zero. Late answers are refused. Closing the browser does not stop the clock; returning resumes. An abandoned attempt is closed and scored when next viewed.
- One attempt unless the Admin allows another; all attempts are kept.
- Marks = sum of marks for correct answers; no negative marking; unanswered = 0. Rating = marks ÷ total × 10, one decimal; **Passed** at or above the pass rating.
- The participant sees marks, rating and pass or not, never the correct answers. Answer keys are never sent to the portal's browser. The Admin sees every attempt, answer by answer, and the time taken.
- Deleting a requirement keeps results under the saved title and closes its test. Deleting a participant deletes their attempts.
- Admin actions, test starts and submissions go to the audit log, with the participant's username as actor (never `actor(request)` on the portal, which holds the session stamp).
- Database string columns are `Text`. Modules never import each other. Each UI component has its own CSS file. Templates are named `interview_*.html`. README updated with every behaviour change.
- Commits follow `.claude/skills/git-workflow`: on the current branch, `type: summary`. Stage only this stage's files; the owner's uncommitted files are left alone.
- Before Task 1, `README.md` has no uncommitted changes. Activate with `. .venv/bin/activate`. Baseline: ui_kit 58 passed; ai_kit 43 passed, 1 skipped; application 490 passed, 9 skipped.

## Review Focus

1. Answers or a submission arriving after the deadline plus grace never change the marks. (Task 2)
2. Start pressed twice, two open tabs, or an answer saved while submitting: one attempt, and its score matches its stored answers. (Task 2)
3. Nothing the portal sends, before, during or after a test, reveals a correct answer. (Task 3)
4. Another participant's link, attempt or question ID changes and shows nothing. (Tasks 2 and 3)
5. A save that fails on a bad connection is visible to the candidate, and the final submit still carries their choices. (Task 3)

## File Structure

`IM` is `application/app/modules/interview_management`.

| Path | Responsibility |
|---|---|
| `IM/exams/setup.py` | Test settings, opening and closing |
| `IM/exams/marking.py` | Choosing, shuffling and marking: no database |
| `IM/exams/attempts.py` | Starting, answering, finishing and retakes |
| `IM/questions/labels.py` | Removes option labels |
| `IM/web/setup.py`, `IM/web/results.py`, `IM/web/portal.py` | Admin setup, Admin results, portal pages |
| `IM/presenters/{setup,results}.py`, `IM/templates/interview_*.html` | Page data and templates |
| `shared/ui_kit/ui_kit/components/{quiz_question,countdown,answer_review}/` | New components |
| `application/migrations/versions/0011_tests.py` | Schema |

---

### Task 1: Test settings and opening

**Files:** Create `application/migrations/versions/0011_tests.py`, `IM/exams/{__init__,setup}.py`, `IM/web/setup.py`, `IM/presenters/setup.py`, `IM/templates/interview_test.html`; modify `IM/models.py`, `repository.py`, `container.py`, `permissions.py`, `__init__.py`, `presenters/requirements.py`, `web/requirements.py`, `README.md`; test `tests/interview_management/test_setup.py`, `test_web.py`.

**Interfaces (produces):**
- `ExamSetup`, table `interview_test`: `id, requirement_id (unique), question_count, minutes, pass_rating, is_open (default false), created_at, updated_at`.
- `Attempt`, table `interview_attempt`: `id, participant_id (owner FK), requirement_id (indexed), requirement_title, number, minutes, pass_rating, deadline, status ("open" | "submitted" | "expired"), submitted_at (nullable), marks (nullable), total, rating_tenths (nullable), retake_allowed (default false), created_at, updated_at`; unique `(participant_id, requirement_id, number)`. `created_at` is the start.
- `AttemptQuestion`, table `interview_attempt_question`: `id, attempt_id (owner FK), position, text, options (JSON), correct, marks, chosen (nullable)`. The migration creates all three tables.
- `SetupService(repository, requirements, audit)`: `get(requirement_id) -> ExamSetup` (unsaved defaults when none: 10, 30, the requirement's pass score; 404 for a missing requirement); `save(actor, requirement_id, data)`; `open(actor, requirement_id)`; `close(actor, requirement_id)`; `available(requirement_id) -> ExamSetup | None` (the requirement exists, the test is open and enough questions are approved); `states() -> dict[str, str]` ("open" or "closed").
- Errors: "Enter a whole number from 1 to 50.", "Enter a whole number from 1 to 180.", "Enter a whole number from 1 to 10.", and on opening "Approve at least N questions first. M are approved."
- `/interview/requirements/{id}/test`: the three fields with **Save settings**, the state, the approved count, **Open test** or **Close test**, and a warning when an open test has too few approved questions. The Interviews list gains a "Test" column and action.
- `Permission.MANAGE_TESTS`. Audit `test.settings` "Changed test settings", `test.open` "Opened test", `test.close` "Closed test".

- [ ] **Step 1: Write the failing tests:** `test_defaults_start_from_the_requirement`; `test_every_setting_is_checked` (0, 51, 181, 11, blank, "2.5"); `test_opening_needs_enough_approved_questions`; `test_too_few_questions_later_makes_the_test_unavailable`; `test_a_deleted_requirement_is_unavailable`; web `test_setting_up_and_opening_a_test`. Add the models to the migration comparison.
- [ ] **Step 2: Run** — Expected: import errors.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** all suites — Expected: pass.
- [ ] **Step 5: Commit** — `feat: set up and open interview tests`

---

### Task 2: Attempts and marking

**Files:** Create `IM/exams/{marking,attempts}.py`, `IM/questions/labels.py`; modify `IM/questions/writer.py`, `IM/repository.py`, `IM/container.py`, `IM/__init__.py`, `IM/presenters/participants.py` (delete wording); test `tests/interview_management/test_marking.py`, `test_attempts.py`, `test_writer.py`.

**Interfaces (produces):**
- `labels.without_labels(options: list[str]) -> list[str]`: removes leading labels only when all four options carry A, B, C, D in order, written as `A)`, `A.`, `A:` or `(A)` in either case and followed by a space. The writer and `marking.draw` both use it.
- `marking.draw(questions: list[Question], count: int, rng: random.Random) -> list[dict]`: `count` questions in random order, options shuffled, `correct` following its option.
- `marking.rating_tenths(marks: int, total: int) -> int` = `(marks * 200 + total) // (2 * total)`; 0 when total is 0. `passed(attempt) -> bool` is `rating_tenths >= pass_rating * 10`.
- `GRACE_SECONDS = 10`.
- `AttemptService(repository, requirements, setups, audit, clock=service_kit.columns.now)`:
  - `latest(participant_id, requirement_id) -> Attempt | None`, settled first
  - `settle(attempt) -> Attempt`: finishes an open attempt past deadline plus grace
  - `start(participant, requirement_id) -> Attempt`: returns the open one if there is one; refuses with `Rejected("not_open")` or `Rejected("no_attempt")`
  - `questions(attempt_id) -> list[AttemptQuestion]` by position
  - `answer(participant_id, attempt_id, question_id, option: int) -> bool`: false when finished, late, not theirs, or not a question and option of this attempt
  - `submit(participant_id, attempt_id, choices: dict[str, int]) -> Attempt`: applies valid choices only if in time, then marks; repeating it changes nothing
  - `allow_retake(actor, attempt_id)`: only the latest, finished attempt
  - `seconds_left(attempt) -> int`, never negative; `time_taken(attempt) -> int` seconds, at most the limit
- A second attempt is possible only if the latest one has `retake_allowed`.
- Status when finished: "submitted" if at or before the deadline, otherwise "expired" with `submitted_at` equal to the deadline.
- `Repository.save_answers(attempt_id, choices) -> bool` and `Repository.finish(attempt_id, ...) -> bool`: each first updates the attempt row where `status = 'open'` in the same transaction, which locks it, so an answer cannot land after marking. `finish` reads the answers and writes the marks in that transaction. `delete_participant` removes attempts and their questions.
- Dates read back without a time zone (SQLite) are treated as UTC.
- Audit `test.start` "Started test", `test.submit` "Submitted test" (also when settled; detail says which), `test.retake` "Allowed another attempt". The participant delete confirmation reads "Delete this participant, their test assignments and results?".

- [ ] **Step 1: Write the failing tests** with a clock the test moves:
  - marking: shuffled options keep the right one correct over 200 seeds; ratings `1/3 → 33`, `2/3 → 67`, `13/20 → 65`, `0/0 → 0`; pass at exactly the pass rating; labels removed only when all four match in order (`"A. Smith"` alone stays)
  - `test_an_attempt_copies_its_questions` (edit, reject and delete afterwards change nothing)
  - `test_starting_twice_gives_the_same_attempt`, including two starts run together
  - `test_answers_are_saved_and_can_change`
  - `test_foreign_ids_and_bad_options_are_refused`
  - `test_nothing_late_counts` (answer and submit at deadline + 9s accepted, at + 11s ignored)
  - `test_an_abandoned_attempt_is_marked_when_next_seen`
  - `test_submitting_twice_changes_nothing`
  - `test_one_attempt_unless_another_is_allowed`, also after the assignment is removed and added again
  - `test_closing_stops_new_starts_only`
  - `test_deleting_a_participant_removes_attempts`
- [ ] **Step 2: Run** — Expected: import errors.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** all suites, then the concurrent tests on the README's throwaway PostgreSQL — Expected: pass. Unset `TEST_PGVECTOR_URL` afterwards.
- [ ] **Step 5: Commit** — `feat: run timed attempts and mark them`

---

### Task 3: Taking the test on the portal

**Files:** Create `components/quiz_question/{quiz_question.html,.css,.js}`, `components/countdown/{countdown.html,.css,.js}`, `IM/templates/interview_portal_start.html`, `interview_portal_quiz.html`, `interview_portal_result.html`; modify `ui_kit/models.py`, `ui_kit/__init__.py`, `IM/web/portal.py`, `IM/__init__.py`, `README.md`; test `tests/interview_management/test_portal_quiz.py`, `shared/ui_kit/tests/test_components.py`, `test_countdown_js.py`, `test_quiz_question_js.py`.

**Interfaces (produces):**
- `ui_kit.QuizQuestion(id: str, number: int, text: str, marks: str, options: Sequence[str], chosen: int | None, save_url: str)`: radios named `q_<id>` with values 0–3, each saving on change, and a status line. No field for the correct answer.
- `quiz_question.js`: shows "Saved" after a successful save and "Not saved. Choose it again." after a failed one, including no connection.
- `ui_kit.Countdown(seconds: int, form_id: str)`: counts down from the seconds the server gave, using elapsed time rather than the computer's clock; at zero submits the form without asking, once. Its **Submit** button asks "Submit your answers? You can't change them afterwards."
- `GET /tests/{assignment_id}` shows, in this order: the running attempt's questions and countdown; else the result of the latest finished attempt, with **Start again** if another is allowed and the test is available; else the instructions (number of questions, minutes, "The clock keeps running if you close the page. You have one attempt.") with **Start**; else "This test isn't open yet."
- `POST /tests/{assignment_id}/start` redirects to the page. `POST .../answers` (`question`, `option`) replies 204, or 409 when refused. `POST .../submit` (`attempt`, `q_<id>` values) redirects to the page.
- Every route checks the assignment belongs to the signed-in participant, else the "doesn't open a test" page.
- Result: "Marks 7 of 10", "Rating 7.0 / 10", **Passed** or **Not passed**, and "Time ran out" when it did.
- "My tests" shows each test's state: Not open, Ready, In progress, Passed or Not passed with the rating.

- [ ] **Step 1: Write the failing tests:** component tests; headless script tests (countdown submits at zero once and shows `mm:ss`; save status messages); web `test_start_answer_submit_and_see_the_rating`; `test_returning_resumes_with_saved_answers`; `test_no_portal_reply_reveals_the_correct_answer` (every page and reply, with questions whose correct option position and quote are unique marker text; no `correct`, quote or passage appears, and options carry only their position); `test_another_participant_cannot_answer_or_submit`; `test_a_post_without_a_csrf_token_is_refused`; `test_a_late_page_shows_the_result`.
- [ ] **Step 2: Run** — Expected: 404 and missing components.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** all suites — Expected: pass.
- [ ] **Step 5: Commit** — `feat: take timed tests on the portal`

---

### Task 4: Results for the Admin

**Files:** Create `IM/web/results.py`, `IM/presenters/results.py`, `IM/templates/interview_results.html`, `interview_result.html`, `components/answer_review/{answer_review.html,.css}`; modify `ui_kit/models.py`, `ui_kit/__init__.py`, `IM/__init__.py`, `README.md`, `docs/architecture.md`; test `tests/interview_management/test_results.py`.

**Interfaces (produces):**
- Menu "Results" (`/interview/results`, icon `la-poll`): every attempt, newest first, open ones settled first. Columns Participant, Requirement (saved title), Attempt, State (In progress, Submitted, Time ran out), Marks, Rating with Passed or Not passed, Started, Time taken. Search by name, username or title; pagination; View.
- `/interview/results/{attempt_id}`: the summary, then each question with its options marked **Chosen** and **Correct**, "Not answered" where empty, and marks earned. **Allow another attempt** on the latest finished attempt; once allowed it says "Another attempt is allowed."
- `ui_kit.AnswerReview(number, text, options, chosen: int | None, correct: int, marks: str)`.
- Dashboard tiles "Tests taken" and "Passed".

- [ ] **Step 1: Write the failing tests:** `test_results_list_every_attempt`; `test_an_abandoned_attempt_is_marked_on_the_results_page`; `test_one_attempt_shows_each_answer`; `test_allowing_another_attempt`; `test_results_survive_a_deleted_requirement`; `test_results_text_is_escaped`; and that the portal has no `/interview/results`.
- [ ] **Step 2: Run** — Expected: 404.
- [ ] **Step 3: Implement**; README gains the whole test flow and removes "Taking a test is not built yet".
- [ ] **Step 4: Run** all suites, and the README's PostgreSQL tests with `alembic upgrade head`, `downgrade 0010`, `upgrade head` — Expected: pass. Unset `TEST_PGVECTOR_URL`.
- [ ] **Step 5: Commit** — `feat: show interview results to the admin`
- [ ] **Step 6: Ask the owner before restarting.** Back up as the README says, check no background job is running, then `docker compose up -d --build` (applies migration 0011). Then the owner sets up a test, opens it, takes it from another computer and compares the rating on both sides.
