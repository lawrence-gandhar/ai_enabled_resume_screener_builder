# Interview Management System: design

Dataflow: [system_designs/interview_management/data_flow.drawio](../../system_designs/interview_management/data_flow.drawio)

Approved 2026-12-01. No product code is written until the detailed plan for a stage is written from it.

## Context

The Admin loads PDFs, vectorizes them, links them to requirements and gets timed multiple-choice tests written from them. Staff and candidates sign in with accounts the Admin creates, take the test and see their rating immediately. Scores serve hiring candidates and assessing own staff equally.

## Decided by you
- Admin does everything, including creating accounts. No BA role.
- A local model writes questions; the Admin approves them before anyone sees them.
- A separate test portal service serves test takers (approach B).
- Questions are time bound, multiple choice, marked, and the rating shows immediately.
- Documents and requirements are many-to-many.

## Approaches
| Approach | Trade-off | Result |
|---|---|---|
| A. One web app | Least to run; opening it to candidates exposes Admin login, CVs and connections | Rejected |
| **B. Separate test portal, same code** | One more service and port; Admin pages do not exist on the portal | **Chosen** |
| C. Separate application and database | Duplicates requirements and sign-in, reverses the one-application decision | Rejected |

```
Admin       ─→ web    :8000 (this computer)  ─┐
Test takers ─→ portal :8001 (opened by you)  ─┴─→ PostgreSQL + pgvector, Redis
web ─jobs→ worker ─→ AI gateway
```

## Behaviour

Items marked (my call) were chosen by the builder and approved with this design.

### Admin pages (menu group "Interview Management")
**Documents**
- Upload PDFs. Uploading only stores them. An identical file is rejected; link the existing one instead. (my call)
- Tick files, press **Vectorize**. States: Not vectorized, Queued, Processing, Ready, Failed with reason.
- Link each document to one or more requirements, from the document or from the requirement. Text PDFs only, same size limit as CVs; up to 200 pages (`INTERVIEW_MAX_PAGES`, changed 2026-12-01: the 20-page CV limit was too low for study material).

**Interviews** (one test per requirement, my call)
- Requirements are the existing Resume Builder ones. Select one to see its documents, questions, settings, participants and results.
- **Generate questions**: Admin enters how many (1–50). They are spread over the must-have and nice-to-have lines. For each line the most relevant pieces of the linked, vectorized documents are retrieved and given to the model.
- Each question has 4 options, one correct (my call), 1 mark by default, and the source quote and document. A question whose quote is not in the source, or that repeats an existing one, is discarded.
- Review: edit, approve, reject. Only approved questions are used.
- Test settings: number of questions, time limit in minutes for the whole test (my call, not per question), pass rating (starts at the requirement's pass score). A test can be opened only when enough questions are approved.

**Participants**
- Name, username, type (Staff or Candidate), password typed or generated and shown once. Reset password, disable, delete.
- Select participants for a requirement's test, then copy each one's link. No email is sent. (my call)
- Participants are entered by hand; they are **not** imported or suggested from Resume Builder People. (my call)

### Test portal
- Pages: log in, My tests, instructions with **Start**, the test, the result. Nothing else exists on this service.
- A link opens one assigned test and still requires that participant's own login.
- All questions on one page; each answer is saved when chosen. (my call)
- Each attempt picks questions at random from the approved set and shuffles questions and options. (my call)
- The server holds the deadline. The browser shows a countdown and submits at zero. Late answers are refused (a few seconds' grace for the network). Closing the browser does not stop the clock; returning resumes. An abandoned attempt is closed and scored when next viewed.
- One attempt. The Admin can allow another; all attempts are kept. (my call)

### Marks and rating
- Marks = sum of marks for correct answers. No negative marking. Unanswered = 0. (my call)
- Rating = marks obtained ÷ total × 10, one decimal; **Passed** at or above the pass rating. (my call, matches the 1–10 scale already used)
- The participant sees marks, rating and pass or not, but **not** the correct answers, so questions do not leak. (my call)
- The Admin sees every attempt, answer by answer, and time taken.

## Rules for data
- Database text columns are `TEXT` with no length limit.
- An attempt stores its own copy of questions, options, answers and marks, so later edits or deletions never change a result.
- Deleting a document removes its file and vectors; approved questions stay, marked "source removed". (my call)
- Deleting a requirement in Resume Builder keeps interview results under the saved title and closes its test. (my call)
- Deleting a participant deletes their attempts.

## Security
- Passwords are stored hashed (scrypt) and never logged.
- The portal has its own session cookie and session store, accepts participant accounts only, and is given neither the encryption key nor the Admin password. A participant cannot take the Admin's username.
- Disabling or deleting an account takes effect on the next request.
- Login attempts are limited per username and address.
- Answer keys are never sent to the browser.
- The portal listens on this computer only until you set `PORTAL_BIND`. Opening it to other computers needs HTTPS in front of it; **no HTTPS server is included** (my call). The README will explain this.

## Not in this version
BA role, emailing links, proctoring or tab-switch detection, question types other than single-answer multiple choice, scanned PDFs, per-question timers, using test results in CV matching, mobile layout.

## How it is built
- New module `application/app/modules/interview_management/`, added through `Module` ([application/app/module.py](../../application/app/module.py)) in `application/app/main.py`. It owns its tables; migration `0007`.
- New shared package `shared/ai_kit/`, moved out of Resume Builder: `llm/` (OpenAI-compatible gateway client), `resumes/pdf.py`, `resumes/chunking.py`, `resumes/files.py`, and `jobs.py` (queue, `submit`, `guarded`, `is_busy`). The `Module` contract gains job handlers so [application/app/worker.py](../../application/app/worker.py) runs both modules' jobs.
- Requirements reach the module through a small read-only interface (list, get) declared beside the module contract, implemented by Resume Builder and passed in by `main.py`. Modules still never import each other, enforced by `application/tests/test_application.py`.
- `create_web_app` ([shared/service_kit/service_kit/app.py](../../shared/service_kit/service_kit/app.py)) takes the authenticator, permission checker, session namespace and shared pages as inputs. The authenticator becomes async so participant accounts can be checked in the database.
- New entry point `app/portal.py`; new `portal` service in `compose.yaml` from the same image; new volume `interview_files`; settings `PORTAL_BIND`, `PORTAL_PORT`, `PORTAL_URL` (used to build links). `PORTAL_URL`, the page limit and the AI gateway are now changed on the Settings page ([design](../settings/design.md)); `PORTAL_BIND` and `PORTAL_PORT` stay in `.env` and are shown there read-only.
- Screens reuse `ui_kit` components (table, file_upload, offcanvas, pick_list, job_progress, pagination, badge, modal). New components, each with its own CSS: question review, quiz question, countdown.
- Admin actions, logins, test starts and submissions go to the audit log.
- Left to the builder: table columns, addresses, prompt wording, retrieval size.

## Stages
Each gets its own detailed plan in `docs/interview_management/plans/`, is test-first, and leaves the app working.

1. **Shared foundations**: move code into `ai_kit`; job handlers in the module contract. No behaviour change.
2. **Documents**: upload, vectorize, link to requirements.
3. **Questions**: generate, ground, review.
4. **Participants and portal**: accounts, assignments, links, portal service.
5. **Tests and results**: timed attempts, marking, rating, Admin results.

## First steps after approval
1. Create branch `feature/interview-management` from the current branch.
2. Save this design to `docs/interview_management/design.md` and the dataflow to `system_designs/interview_management/`.
3. Write the stage 1 plan (superpowers:writing-plans) for your review.

`README.md` and `docs/architecture.md` are updated in every stage that changes behaviour, setup or settings.

## Verification
- `(cd shared/ui_kit && pytest) && (cd application && pytest)` after every stage; pgvector tests against a throwaway database.
- New tests: many-to-many links, grounding and duplicate rejection, deadline and late answers, marking, answer keys absent from portal pages, participants refused by every Admin page, Admin pages missing on the portal.
- End to end with `docker compose up -d --build`: upload, vectorize, generate, approve, create participant, take the test on port 8001, check the rating on both sides. Needs the AI gateway and its two keys.
