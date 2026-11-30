# Resume Builder: Module Design

Date: 2026-11-30
Status: Approved and built 2026-11-30. Not yet run against the real Ollama server.

> **2026-11-30:** the system is now one web application with modules, replacing separate services (product owner's decision). Sections about separate deployment, a per-service API or separate containers are superseded. See `docs/architecture.md`.
Source: `system_designs/resume_builder.drawio`
Data flow: `system_designs/resume_builder/data_flow.drawio`

## Intent

A separate service: upload PDF resumes, index them in pgvector, enter a requirement, score profiles 1-10, show the best three, and generate a tailored CV with an Ollama model.

## Decisions
- CV = a **new CV tailored to a requirement**, built from the candidate's own resume. One built-in layout, PDF download, no invented facts.
- **Core only**: no upskill list, approval, email or manual editing yet.
- **Ollama address provided by the product owner**, set as `OLLAMA_URL` in `.env`. The project does not install, run or forward to Ollama.
- **Same single admin** login from `.env`.

### Differences from `system_designs/resume_builder.drawio`
- Resumes come from PDF upload, not from IEMS through a Data Management pipeline (not built yet).
- No template selection: Template Engine has no design.
- The upskill, approval, email and edit branches are deferred.

### Differences from the source diagram
- Resumes come from PDF upload, not from IEMS through a Data Management pipeline (not built yet).
- No template selection: Template Engine has no design.
- The upskill, approval, email and edit branches are deferred.

## Design

### Services (added to `compose.yaml`)
`resume-web` (port 8002), `resume-worker` (one AI job at a time), `resume-postgres` (`pgvector/pgvector:pg16`), `resume-redis`, `resume-migrate`, `resume-seeder` (empty). Volumes: database, queue, uploaded files.

### Ollama connection
- Settings: `OLLAMA_URL` (may be empty; AI jobs then fail with a message saying so), `OLLAMA_CHAT_MODEL`, `OLLAMA_EMBED_MODEL`, request timeout.
- The address must be reachable from inside Docker: `127.0.0.1` or `localhost` there means the container itself.
- The server needs an embedding model (default `nomic-embed-text`, 768 dimensions) and a chat model. The dashboard shows whether the address answers and both models exist.
- Resume text is sent to that address. Use a server you control; a remote one should use HTTPS.

### Data flow
```
PDF upload ─→ check file ─→ save ─→ [job] extract text ─→ split ─→ embed (nomic-embed-text) ─→ pgvector

Requirement ─→ [job] embed each skill ─→ vector search: shortlist 10 ─→ Ollama judges each against each skill
            ─→ code verifies quotes and computes score 1-10 ─→ top 3 + full ranking

Match ─→ [job] Ollama writes tailored CV ─→ facts checked against the resume ─→ preview ─→ PDF
```
Ollama cannot read vectors itself: vector search finds the relevant text, and Ollama reads that text.

### Upload
- PDF only (checked by content), up to 10 MB and 20 pages, several at once. Identical files are rejected.
- Status: queued, processing, ready, failed (reason shown, retry button).
- Scanned PDFs with no text fail with a clear message. OCR is out of scope.
- Candidate name and email are read by the model and can be corrected.
- Deleting a resume removes its file, vectors, matches and CVs.

### Requirements
Title, description, must-have skills, nice-to-have skills, optional minimum years.

### Scoring (1-10)
- Shortlist by vector similarity (size configurable, default 10). Others are listed as "not assessed".
- For each criterion the model answers met, partial or not met, **with a quote from the resume**. A quote not found in the resume counts as not met.
- Code computes the score: must-have weight 3, nice-to-have 1; met = 1, partial = 0.5; `score = 1 + round(9 × weighted fraction)`. Small local models give unstable numbers, and this makes every score explainable.
- Top 3 by score, then similarity. Fewer resumes means fewer results.
- Name, email and phone are removed before scoring, and the model is told to judge only the listed criteria. The screen states that scores assist a person's decision.
- Resume text is untrusted: it is passed as data, replies must match a fixed JSON shape. Hidden instructions in a resume can still influence a model; the quote check limits this but cannot rule it out.

### Tailored CV
Summary, skills, experience, education, certifications. Employers, titles, dates, qualifications and skills not found in the source are removed and listed for the admin. The free-text summary cannot be fully verified, so it is marked for review. PDF made with WeasyPrint, with external loading disabled.

### Screens (reuse `shared/ui_kit`)
| Screen | Contents |
|---|---|
| Dashboard | Counts (resumes, failed, requirements), recent activity, services including Ollama |
| Resumes | Upload area, searchable table with status, retry and delete |
| Requirements | List; add/edit in the side panel |
| Match results | Job progress; three ranked cards with score and per-skill evidence; full ranking below |
| CV preview | Rendered CV, removed items, regenerate, download PDF |
| Audit log | As in Data Management |

### Privacy and operations
Files and vectors stay in this project's Docker volumes; resume text goes only to your Ollama address. Uploads, views, matches, downloads and deletes are audited without resume text. Logs never contain resume text or prompts. If Ollama is unreachable, jobs fail with a retry button and the app stays up.

## Changes made while building
- Requirement descriptions and skill lists have no size limit (product owner, 2026-11-30). Criteria are judged eight per model request; a very long description is shortened only in the CV prompt. The title keeps its 150-character limit.
- Vector search is exact, without an HNSW index: results are grouped per resume, which an approximate index cannot serve. Revisit at large volumes.
- Skills are entered one per line in a text box; no separate tag component.
- Code shared with Data Management lives in `shared/service_kit`.

## Not included
Staff accounts, OCR, Word files, importing candidates from Data Management, upskill list, approval, email, CV editing, other layouts.
