# Resume Builder: Module Design

Date: 2026-11-30
Status: **Version 2 approved 2026-11-30, partly built.** People and profiles (stage 1) and stored ratings (`plans/2026-12-01-stored-ratings.md`) are built; BA editing, merge and the CV editor are not.
Data flow: `system_designs/resume_builder/data_flow.drawio`
Original diagram: `system_designs/resume_builder.drawio`
System shape: `docs/architecture.md` (one web application made of modules)

Items marked *(call)* were decided while writing the design and can be changed.
Revised 2026-12-01: CVs are read once, every CV is rated in the background and answers are reused.

## Intent

The BA team needs one record per person with all their details in PostgreSQL, a list of everyone who meets a requirement with met and unmet skills highlighted, and CVs they can edit and generate when they choose.

Version 1 falls short: every uploaded PDF is an unlinked candidate holding only text and vectors, only 10 are assessed, only the top 3 are explained, and a generated CV cannot be edited and is overwritten on regeneration.

## Goals
- Uploading a CV creates or updates a person and stores all their details.
- A person has many CVs: uploaded files and created ones.
- The BA team edits CVs and adds sections, experience and skills.
- Everyone reaching a requirement's pass score is listed, with evidence per skill.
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

## Data (migrations `0004` to `0006`, one per build stage that changes tables)

| Table | Contents |
|---|---|
| `person` | name, email (unique when present, ignoring case), phone, location, links, headline, summary, fields corrected by the BA, other emails *(call)* |
| `person_skill`, `person_experience`, `person_education`, `person_certification`, `person_project`, `person_section` | One row per item. `person_section` holds anything else: languages, awards, custom. Each row has origin (`cv` or `ba`), source resume, who and when, a normalised key and a hidden flag |
| `resume` | Gains `person_id` and `extracted` (what was read from that file) |
| `cv_document` | Replaces `tailored_cv`: person, optional requirement, title, content, removed items, status. Many per person and requirement |
| `requirement` | Gains `pass_score`, 1 to 10, default 7 |
| `criterion_answer` | One CV's answer to one criterion: verdict and quote. Replaces `match_run` and `match_result` |
| `rating` | Score per requirement and person: one row per CV and one combined |
| `rating_state` | Progress and failure of each CV's rating job |

## Upload and reading

PDF → check file → save → text → vectors → model extracts every detail into a fixed shape → code keeps only what is found in the text → saved on the resume → person profile rebuilt.

- PDF only (checked by content), up to 10 MB and 20 pages, several at once. Identical files are rejected.
- Status: queued, processing, ready, failed (reason shown, retry button).
- A CV is read once. Only a failed or unread file can be read again; to force it, delete and upload the file. Scanned PDFs fail with a clear message.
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

- Every read CV is rated against every requirement, in the background. There is no shortlist and no manual match run.
- Uploading a CV rates only that CV. Saving a requirement rates only criteria not answered before.
- A criterion is the same as an earlier one when it matches ignoring case, spacing and punctuation. Its saved answer is reused, also after the earlier requirement is deleted.
- Step 1, stored data: a criterion equal to a skill read from the CV is met (keeping `+` and `#` so that C, C++ and C# stay different *(call)*).
- Step 2, model: the remaining criteria are judged against the CV's stored reading, redacted, as met, partial or not met, with a quote. A quote not found counts as not met. Eight criteria per request. Neither the PDF nor its raw text is used.
- A criterion the model leaves out of its reply is not saved; the CV's rating is marked failed and can be retried.
- Score, computed by code: must-have weight 3, nice-to-have 1; met = 1, partial = 0.5; `score = 1 + round(9 × weighted fraction)`.
- **Combined score** *(call)*: for each criterion the best answer from any of the person's CVs, plus their profile skills. The model does not add up evidence spread over CVs.
- A person meets the requirement when the combined score is at least the pass score.
- The highest scoring CV is recommended, the newest on a tie. Any CV can be chosen.
- A criterion not yet judged shows as **Not checked**, adds nothing, and marks the score provisional.
- Saving a requirement ranks people at once from saved answers; the rest fill in, best ranked first *(call)*.
- The years criterion reads "At least N years of work experience" *(call)*.
- **Rate now** appears when something is unrated and nothing is running. Changing the Ollama model does not re-rate *(call)*.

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
| Dashboard | Counts (people, CVs, failed uploads, requirements), recent activity, services including Ollama |
| People (replaces Resumes) | Upload area, searchable table with status, merge |
| Person | Details and skills with origin badges; add, correct and hide; uploaded and created CVs; combined and per-CV score for every requirement |
| Requirements | List; add and edit in the side panel, including pass score |
| Results | Progress; **Meets requirement** and **Below pass score** lists; each row expands to the combined verdicts and each CV's score and evidence; View person, Create CV, Download |
| CV editor | Sections with add, edit and reorder; preview; download PDF |
| Audit log | As in Data Management |

```
Meets requirement (4)                         pass score 7
  Asha R.   9/10  [Python met][SQL met][Docker partial][AWS not met]   [View] [Generate CV]
  Ben K.    7/10  [Python met][SQL met, BA][Docker not met]            [View] [Generate CV]
```

Highlighting uses colour and a mark or word, never colour alone.

## Ollama connection
- Settings: `OLLAMA_URL` (may be empty; AI jobs then fail with a message saying so), `OLLAMA_CHAT_MODEL`, `OLLAMA_EMBED_MODEL`, request timeout, context size.
- The address must be reachable from inside Docker: `127.0.0.1` or `localhost` there means the container itself.
- The server needs an embedding model (default `nomic-embed-text`, 768 dimensions) and a chat model. The dashboard shows whether the address answers and both models exist.

## Existing data *(call)*
Each existing resume gets a person (by email) and a **Read again** action to extract details. Existing CVs are carried over to `cv_document`. Old match results are cleared.

## Privacy and operations
- Files, vectors and profiles stay in this project's Docker volumes. CV text goes only to your Ollama address; use a server you control, over HTTPS if remote.
- Name, email, phone and links are removed before matching, and the model is told to judge only the listed criteria. The screen states that scores assist a person's decision.
- CV text is untrusted: it is passed as data and replies must match a fixed shape. Hidden instructions can still influence a model; the quote check limits this but cannot rule it out. It proves words exist, not that they support the verdict.
- Uploads, views, edits, merges, moves, matches, CV generation, downloads and deletes are audited without CV text. Logs never contain CV text or prompts.
- If Ollama is unreachable, jobs fail with a retry button and the app stays up.
- Permissions gain `MANAGE_PEOPLE`.

## Code to reuse
In `application/app/modules/resume_builder/`: `matching/` (evidence, scoring, judge, redaction), `cv/` (grounding, schema, render), `jobs.py`, `repository.py`, `container.py`, `presenter.py`, and the test fakes. Extraction, profile building and merging go in a new `people/` package, one responsibility per file.

## Risks
Rating time grows with CVs × new criteria on a local model, and one worker means uploads wait behind queued ratings.

Extraction now carries the whole design, and the module has never run against a real model. Check `qwen3:4b` (or the chosen model) on real CVs during the first build stage.
