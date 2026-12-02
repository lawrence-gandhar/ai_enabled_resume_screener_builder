# Settings module: design

Dataflow: [system_designs/settings/data_flow.drawio](../../system_designs/settings/data_flow.drawio)

Status: Approved 2026-12-02 (implemented)

The differences between this design and what was built are listed at the end.

## Context

The AI gateway address, its two API keys and the model names live in `.env`. Changing one means editing the file and re-running Docker, because Docker copies `.env` into the containers only when they start. The same is true of upload limits and the portal's link address.

The Admin wants one **Settings** section in the admin app where these are changed, saved in the database, and applied with a **Reload settings** button, with no Docker restart. The goal is faster deployments and a plug and play setup: start the system, open Settings, paste the gateway details, test, reload, work.

## Decided by you

- A new section named **Settings**, with three parts: **API Management**, **File Management**, **Portal Management**.
- The Admin enters the gateway endpoint, the API keys and the model names there. They are read from the database instead of `.env`.
- Secrets that start the system stay in `.env`: `SECRET_KEY`, `DATABASE_URL`, `REDIS_URL`, the Admin password, `ENCRYPTION_KEY` and its ID. Nothing in that group moves.
- Startup-only reads cannot work, so a **Reload settings** button makes saved changes take effect.
- File Management: `MAX_UPLOAD_MB`, `INTERVIEW_MAX_PAGES`. Portal Management: `PORTAL_URL`, `PORTAL_BIND`, `PORTAL_PORT`. `SHORTLIST_SIZE` was on your list.
- Approach A below.

## Goals, non-goals, anti-goals

**Goals**
- Change gateway, limits and portal address from the browser; effect within seconds of **Reload**, in the web app and the worker, without a restart.
- A wrong value must not take AI features down by surprise.

**Non-goals**
- Moving the start-up secrets above out of `.env`.
- Changing Docker's published ports from the browser. Docker fixes them when the container starts.
- Settings history, rollback screens, per-user settings, more than one gateway, editing `.env`.

**Anti-goals** (a failure even if it works)
- Any API key shown back in full, logged, audited, or put in an error message.
- A Reload that silently leaves some process on old values.

## Approaches

| Approach | Trade-off | Result |
|---|---|---|
| **A. New Settings module with its own tables** | Needs the encryption code moved to shared code and an interface for readers; fits the module rules | **Chosen** |
| B. Generic settings store in `service_kit`, each module declares its own fields | Cleaner growth, bigger change, spreads the design across every module | Rejected |
| C. Keep `.env` plus a "reload `.env`" button | Docker passes `.env` in at start, so the app never sees edits; nothing goes to the database | Rejected |

## Behaviour

Items marked (my call) were chosen by the builder of this design and are listed again at the end for you to check.

### The Settings page (menu group "Settings", one page, three sections) (my call: one page)

```
Settings                                            [Test connection] [Save] [Reload settings]
 API Management
   Gateway address   [http://192.168.9.214:8000]
   Chat key          •••• a12e    [Replace]       Chat model   [qwen3:4b]
   Embedding key     •••• 7cd0    [Replace]       Embed model  [nomic-embed-text]
   Wait for a reply (s) [600]     Context size [8192]
 File Management
   Largest file (MB) [100]   Pages read from an interview document [200]   Pages read from a CV [20]
 Portal Management
   Link address for tests [http://192.168.9.214:8001]
   Listens on  127.0.0.1:8001   (fixed by Docker: change PORTAL_BIND / PORTAL_PORT in .env and restart)
 ⚠ Saved changes are not applied yet. Press Reload settings.
```

- **Save** stores the values as a draft and applies nothing. **Reload settings** applies the saved draft everywhere. A banner shows while the draft differs from what is live.
- **API keys** are typed, never shown back. The page shows "•••• " and the last four characters, and **Replace** opens an empty box. An empty box on Save keeps the stored key.
- The gateway address the Admin types receives the chat and embedding keys on every Test, Reload check and job, and an `http://` address sends them in clear text. The page says so beside the address.
- **Test connection** checks the draft values, not the live ones: chat model listed by the gateway for the chat key, and a one-text embedding with the embedding key returning 768 numbers. It reports the same plain messages as the dashboard (not offered, key refused, limit reached, unreachable, timed out).
- **Reload** runs the same test first. If it fails, nothing is applied and the reason is shown; a tick box "Reload anyway" overrides this for any failure, as a deliberate Admin choice, for example when the gateway is being restarted. The override is audited. (my call)
- If the embedding model changed, Reload says that documents and CVs must be vectorized again, as the README already states. It is a warning only: no other module's data or status is changed by Reload. (my call) Test connection still refuses a model that does not return 768 numbers.
- Port and bind address are shown read-only, taken from the environment, with the note above.
- Validation reuses today's limits: file size 1 to 100 MB, CV pages 1 to 200, interview pages 1 to 1000, timeout 5 to 3600 s, context size 2048 to 131072. The address must be an http or https URL.
- Only the Admin sees the page. Menu group, audit and permission follow the other modules.

### What is read live, and what is not

| Value | Where used | Live after Reload |
|---|---|---|
| Gateway address, keys, models, timeout | the gateway client | Yes |
| Context size | sizes prompts (character budget) | Yes |
| Largest file | the check on each upload | Yes. The web server's own request-size cap is fixed at start-up, so it stays at the 100 MB ceiling plus a margin, and the chosen limit is enforced by the check. |
| Pages read | PDF reading | Yes |
| Portal link address | text of test links | Yes |
| Portal bind and port | Docker publish | No (read-only) |

### Reload (how it takes effect everywhere)

- Saving writes a **draft**. Reload writes a new numbered **snapshot** of the draft, in one transaction, and that is the only thing readers use. A process that restarts between Save and Reload therefore reads the old snapshot, never the draft.
- The web app and the worker read the latest snapshot revision before each use (web) or each job (worker), a one-row query, and rebuild their gateway client when the revision changed. A Reload therefore reaches both within one request or job, and works if the web app is ever run with more than one process.
- A running job finishes with the values it started with: the worker reads the live revision once when a job starts and the job's gateway calls all use that pinned snapshot, so a Reload in the middle never mixes two configurations in one job. The web app reads the live revision per request. (my call)
- If a stored key cannot be decrypted (the encryption key changed), the gateway is reported as "not set up" with a message saying the keys must be entered again. Nothing is logged but the setting's name.

### First start and fallback

- **Keys from `.env`:** the first time the Settings page is opened with no draft, the draft is seeded from `.env`, including both API keys, which are sealed straight away. The page then shows "•••• last4" and an empty box on Save keeps them, so first start needs no retyping. (my call)
- With no snapshot, the `.env` values apply exactly as today (`LLM_*`, `MAX_UPLOAD_MB`, `MAX_PAGES`, `INTERVIEW_MAX_PAGES`, `PORTAL_URL`). A new install can run from `.env` alone, or from an empty gateway setup plus the Settings page. The Settings page shows `.env` values as the starting draft, marked "from .env".
- After the first Reload, the database wins for every value in the table above. `.env` is then only the starting default: a later edit to `LLM_*` in `.env` is ignored, and the Settings page says so beside the fields. (my call)
- A key that cannot be decrypted never falls back to the `.env` key; the gateway is reported as "not set up" until the Admin enters the key again. (my call)
- `SHORTLIST_SIZE` is deleted from `.env.example`. No code reads it and the Resume Builder design says there is no shortlist.

## Design

- **New module** `application/app/modules/settings/`, added through its `build` function like the others. It owns the tables `setting_draft` and `setting_snapshot` and a migration (0012).
- **Contract:** `application/app/module.py` gains a `LiveSettings` interface, like `RequirementDirectory`. It returns the current snapshot as typed, read-only values (gateway, limits, portal link address) and its revision, and can hand out a pinned snapshot for one job. Resume Builder and Interview Management receive it as a build argument and never import the Settings module.
- **Wiring:** `build_modules` in `application/app/installed.py` builds the Settings module first and passes its `LiveSettings` to the others, as it already passes `requirements`. The web app and the worker both build modules there, so both get it.
- **Existing settings classes** (`ResumeBuilderSettings`, `InterviewSettings`, `AISettings`) stay: they hold the `.env` values and their validators, and are the fallback source behind `LiveSettings`, so the fallback lives in one place (the Settings module). Services stop reading `max_upload_mb`, `max_pages`, `interview_max_pages` and `portal_url` from them directly and ask `LiveSettings`. (my call) A test already enforces that modules do not import each other.
- **Gateway client:** `ai_kit` gets a client that implements the existing `LanguageModel`, `Embedder` and `ModelStatus` interfaces and asks a provider for the current gateway configuration on each call, rebuilding the underlying HTTP settings when the revision changes. Callers (writer, extractor, judge, vectorizer, dashboard check) are unchanged. The current `GatewayClient` stays as the engine.
- **Encryption:** `AesGcmCipher` and `Sealed` move from `data_management/security/crypto.py` to `shared/service_kit`, so Settings and Data Management both use it without importing each other. Data Management imports it from there; behaviour and stored data are unchanged. Each key is sealed with the context `setting:<name>`.
- **Storage:** values stored as text, per the TEXT-column rule; keys stored as sealed token plus key ID. Updated-by and time are kept on each change.
- **Audit:** `settings.save` (which fields changed, never the values), `settings.test`, `settings.reload` (revision number). Logs never hold keys, addresses with credentials, prompts or CV text.
- **Portal:** gets nothing from Settings. It makes no gateway calls, and has no encryption key by design (see architecture).
- **Dashboard:** the Settings section shows whether a draft is waiting to be applied and which revision is live. The existing "AI gateway" row keeps working.
- **Docs and files:** `docs/architecture.md` (new module), `README.md` (Settings section, "Connect the AI gateway" now points to it, `.env` values become first-start defaults, `SHORTLIST_SIZE` removed), `.env.example`, `compose.yaml` comments, `system_designs/settings/data_flow.drawio`.

## Tests

- Save stores a draft and changes nothing live; Reload applies it; a process restarted before Reload reads the old snapshot.
- Web and worker pick up a new revision on their next request or job; a running job keeps its values.
- Keys are never returned, logged or audited; an undecryptable key gives the "enter again" message; an empty key box keeps the stored key.
- Test connection and Reload's pre-test: success, key refused, model missing, limit reached, unreachable; "Reload anyway".
- Fallback to `.env` with no snapshot; database wins after Reload.
- Validation limits; the larger-file case with the request-size cap; module-isolation test passes.
- The moved cipher decrypts values already stored by Data Management.

## Left to the builder

Table and column names and the migration; the form layout and wording within the sketch; how the revision check is cached within a request; the exact dashboard wording; which shared helper holds the live provider.

## My calls to check

1. One page with three sections, not three pages.
2. Reload runs the connection test first and refuses on failure unless "Reload anyway" is ticked.
3. `MAX_PAGES` (pages read from a CV) is on the File Management screen, with the two limits you listed, because it is the same kind of limit.
4. Timeout and context size are on the API screen with the other `LLM_*` values.
5. Keys show only the last four characters.
6. API keys (not only the start-up secrets) are stored in the database, encrypted with the existing key. I read "do not move secrets" as the start-up secrets that stay in `.env`.
7. After the first Reload the database wins over `.env`; `.env` stays as the first-start default. A later change to `LLM_*` in `.env` is then ignored, and an undecryptable key never falls back to `.env`.
8. The draft is seeded from `.env` on first open, keys included, sealed immediately.
9. A running job is pinned to the revision it started with.
10. "Reload anyway" overrides any test failure and is audited.
11. A changed embedding model only warns; Reload marks nothing stale in other modules.
12. The Settings module is built first in `installed.py` and passes `LiveSettings` to the others as a build argument.

## Built differently from this design

- Test connection and Reload use the saved draft, not unsaved edits in the form; the buttons sit in a separate "Apply" card under the form, not beside Save.
- Field labels differ from the sketch: "Largest upload (MB)", "Most pages in a CV", "Most pages in interview material", "Portal address", "Timeout (seconds)", "Context size (tokens)". The "from .env" mark is the help text "Starting value from .env".
- A key box shows the mask as its placeholder and the help text "Stored key •••• last4"; it is not a Replace button.
- The Reload anyway tick box appears only after a test failure, not before, and not for a "Reload was busy" refusal.
- A Reload whose values equal the latest snapshot adds no new revision and reports that one.
- The page shows "In force: revision N" (or the `.env` values before the first Reload) and the pending warning. The Dashboard's Settings section shows tiles "Live settings" (the revision, or "From .env") and, when a draft is waiting, "Changes waiting".
- The shared "gateway not set up" message now points to Settings, so the Settings page uses it as it is.

## Addition approved 2026-12-02 (not built)

A field "CVs analyzed at the same time" (`analysis_concurrency`, 1 to 32, `.env` default `ANALYSIS_CONCURRENCY`=2) joins API Management for parallel analysis. The details are in [Resume Builder, revision 4](../resume_builder/design.md).
