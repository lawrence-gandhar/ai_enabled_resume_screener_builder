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
| Results | **Choose CVs** list with tick boxes and **Rate selected**; chosen CVs not fully rated, with any failure, **Rate again** and **Remove**; progress; **Meets requirement** and **Below pass score** lists; each row expands to the combined verdicts and each CV's score and evidence; View person, Create CV, Download, Remove |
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
