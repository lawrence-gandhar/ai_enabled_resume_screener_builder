# ai_enabled_resume_screener_builder

One web application, running in Docker, made of modules:

| Module | What it does |
|---|---|
| Data Management | Stores PostgreSQL connections, with encrypted passwords |
| Resume Builder | Analyzes PDF CVs, rates the CVs you choose against requirements and generates tailored CVs |
| Interview Management | Stores PDF documents, writes interview questions from them, and manages the people invited to tests |
| Staff Learning | Lets staff take tests as often as they like, see their growth by requirement on a chart and download study materials; the Admin follows each person's progress. Staff see **Dashboard**, then an **Academy** dropdown that also holds **Tests** and **My results** |
| Academy | Staff-made courses and resources for staff to learn from. Staff have the Academy menu, a working **Resources** page (add a PDF or a link, edit, share, delete, download, and read what others shared), and **Create Course** and **Course Catalog** (create a course of topics and lessons in a category, submit it for review, read other staff's approved courses), **Reviews** (courses assigned to you to review), and **My Learning** (enrol, start, pause, resume and leave a course, mark lessons done and follow progress), and **ratings** (stars and comments on courses and the resources used in them; averages for all, comments for the author), plus the Admin's **Academy** dropdown (Analytics, Categories, Courses, Resources), where the Admin also writes and publishes courses without review |
| Settings | Sets the AI gateway, upload limits and the portal's link address from the browser, without a Docker restart |

The modules share one Admin sign-in, menu, dashboard and audit log. Test takers use a separate portal. In Data Management, choosing tables,
building queries and pipelines are not built yet. In Resume Builder, editing a CV or a profile by
hand and merging people are not built yet.

## Run

Requires Docker with Docker Compose, and access to an OpenAI-compatible AI gateway (chat and embeddings) for Resume Builder and Interview Management.

```bash
python3 scripts/init_env.py      # once: creates .env (random secrets; PostgreSQL is postgres / 1234)
scripts/portal_cert.sh localhost # once: a self-signed HTTPS certificate in certs/ (use this computer's IP to share it)
docker compose up -d --build
```

Open https://localhost:8000 (or your `WEB_PORT`) and log in with `ADMIN_USERNAME` and `ADMIN_PASSWORD`
from `.env`. Both web pages use HTTPS, because browsers allow the camera and screen sharing (used to
proctor tests) only on secure pages. The certificate is self-signed, so the browser warns once: choose
Advanced, then Proceed. In production, put a real certificate in `certs/portal.crt` and `certs/portal.key`.

| Task | Command |
|---|---|
| Stop, keeping the data | `docker compose down` |
| Delete the application **and all its data** | `docker compose down -v` |
| Apply a change in `.env` | `docker compose up -d` |
| Follow background jobs | `docker compose logs -f worker` |

- Participants use the [test portal](#test-portal) at https://localhost:8001.
- Both ports are reachable from this computer only, unless you change `WEB_BIND` or `PORTAL_BIND`.
- Set a strong `POSTGRES_PASSWORD` outside local development. Changing it after the first start does
  not change the password stored in the database.
- Back up `ENCRYPTION_KEY` separately from the database. Stored connection passwords cannot be
  recovered without it.

## Resume Builder

A person's page is in tabs, with **Details** open first: Details, Skills, Experience, Education, Certifications,
Projects, Other details, Uploaded CVs and Ratings. A tab with nothing in it says so; a count shows on the ones
that have something. The page keeps your tab when it refreshes itself during background work.

### Fetch a profile from IEMS

**Fetch profile**, beside **All people** on a person's page, asks IEMS (the company's employee system) for that person's
profile by their email, and fills the page: name, headline, location, summary, skills, certifications, projects,
experience, the IEMS employee ID and the photo. Set the address and key in `.env` and restart the web service:

```
IEMS_BASE_URL=https://teamtracking.24livehost.com   # the live site
IEMS_HOST=                       # only for a name that public DNS does not know (such as
IEMS_HOST_IP=                    # teamtracking.local + 192.168.9.213); leave both empty for live
IEMS_API_KEY=...                 # a secret: keep it in .env, never commit it
```

- Only the **web** service gets the key; the test portal and the worker do not.
- It is read-only. Fetching again **replaces** what an earlier fetch added, so nothing is duplicated, and the photo is
  replaced too (removed if IEMS has none any more; kept if the download fails). Rows from CVs and from the BA team are
  never changed, and an item a CV already has is not added twice. Rows from IEMS show **From IEMS**; a previous
  employer shows **Confidential employer**, as IEMS asks that it is not used in client-facing CVs without approval.
- Name, headline, summary and location from IEMS are kept as corrected by hand, so a later CV upload does not overwrite them.
- The **whole** reply is kept in PostgreSQL, in `person_iems_profile` (`jsonb`, one row per person, replaced on each
  fetch), without the photo's expiring link. **View the full IEMS data (JSON)** on the Details tab shows it.
- The **photo** is a file, in the `resume_files` volume under `photos/`, not in the database: back that volume up with
  the database. Fetch profile brings it back if it is lost.
- Each fetch is in the audit log (`person.fetch`). Every failure has its own message: wrong key, no such employee,
  rate limit, service off, unreachable.
- Upgrading needs migrations `0032` (adds the existing participants to People) and `0033` (the IEMS table).

### Connect the AI gateway

All model traffic goes to one OpenAI-compatible gateway (`/v1/chat/completions` and `/v1/embeddings`),
so you can watch it there. Open **Settings** and enter the gateway address (default
`http://192.168.9.214:8000`). A portal API key covers one service, so you need two: a chat key and an
embedding key. Enter the chat and embedding model ids shown in the portal. The models must be
**started in the portal and granted to the key's user**, and the embedding model must return 768
dimensions. Rate limits and quotas apply. The **Dashboard** shows whether both models are available.
`localhost` in the gateway address means the container itself.

The `LLM_*`, `MAX_UPLOAD_MB`, `MAX_PAGES`, `INTERVIEW_MAX_PAGES` and `PORTAL_URL` values in `.env`
are first-start defaults: they fill **Settings** the first time you open it. Change them in
[Settings](#settings-page) afterwards; `.env` edits to them are ignored once you have pressed **Reload settings**.

### Use it

The model runs only when you press **Analyze selected**, **Analyze all**, **Analyze**,
**Rate selected**, **Rate again**, **Create CV** or **Generate again**.

1. **Upload** CVs on **People**. Uploading only stores them, listed under **CVs not analyzed**.
2. **Analyze** them: tick files and press **Analyze selected**, or press **Analyze all**. Each CV is
   analyzed once. CVs with the same email belong to one person, who appears after the analysis.
   The CVs you chose run as one [batch](#batches-side-by-side-pause-and-retry).
3. **Add a requirement** on **Requirements**: must-have and nice-to-have lines, optional years of
   experience and a pass score from 1 to 10 (7 unless changed).
4. **Choose what to rate**, from either side, then press **Rate selected**:
   - on a requirement's **Matches** page, tick one or more CVs;
   - on a person's page, press **Choose requirements** beside a CV and tick one or more.

   Both lists put likely matches first, from listed skills and earlier answers, without a score.
5. **Read the results** on the **Matches** page. People are listed under **Meets requirement** or
   **Below pass score**, each as a table that scrolls sideways: one row per person, one coloured dot per
   criterion (green met, orange partial, red not met, grey not checked). Click a name to see each criterion with the quote behind it. The best CV is
   marked **Recommended**. **Download** it, **Create CV** for a tailored PDF, or **Remove** it from
   the requirement.
6. **Compare** candidates: tick 2 to 5 people on the **Matches** page and press **Compare selected**.
   The page puts them side by side, one row per criterion with the verdict and the quote behind it,
   then lists what only one of them meets and what none of them meets. It reads the stored ratings
   and never asks the model. A criterion not checked is shown as **Not checked**, not as failed.

**People** shows each person's skills and the five best requirements they fit, with **+N more** for
the rest. Everyone added under **Participants** is on the People list too (matched by email, so a CV uploaded
later with the same address joins them). People who were participants before this existed were added once, by
migration `0032`. A person's page shows which requirements each CV fits and every score.

### Batches: side by side, pause and retry

Pressing **Analyze** or **Rate** starts one batch for the CVs you chose. The batch runs on LangGraph:
each CV is its own worker, and up to **CVs analyzed at the same time** of them (Settings, API
Management, 1 to 32, default 2) run together. A local Ollama gains little above 2 or 3; a hosted gateway
may allow more. The number is read when a batch starts.

- A temporary model failure (timeout, unreachable, rate limited) is tried again up to 3 times with
  growing pauses. A CV that still fails is marked failed with the reason; the others carry on, and
  the batch ends **Finished with failures**. A CV whose rating the model left incomplete (criteria
  missing from its reply) also counts as failed, so **Retry failed** can run it again.
  Criteria are asked 8 at a time with a schema that requires exactly 8 answers, so a small model cannot
  return an empty list; any left unanswered are asked again once before the CV is marked failed.
- The batch status above the lists shows done, failed and waiting counts, with **Pause**,
  **Resume** and **Retry failed**. The counts move as each CV finishes. **Pause** shows
  *Pausing after the current steps* while a call to the model that is already running finishes;
  **Resume** appears once the batch has really stopped. **Resume** also continues a batch cut off by a restart (after an
  hour without any CV finishing, the batch is treated as lost). **Retry failed** runs only the CVs that failed, or
  that never finished if the run itself broke; for a rating batch the failed ratings are queued again first.
- Under the counts, a list shows what the CVs at work are doing, so you need not watch the screen: the
  step in plain words (*Reading the PDF*, *Reading the CV with the model*, *Indexing the text*,
  *Matching to a person*, *Rating against the requirement*), how long it has been on that step, and
  *Retrying, attempt 2 of 3* after a temporary failure. A paused CV shows where it stopped, a failed one
  its reason, and one that has not moved for an hour shows **Stalled**. It lists up to 8 CVs (those at work
  first) and counts the rest.
- Rating a CV is itself a small graph of steps (plan, judge, save, score). A long CV is judged part by part, side
  by side, and the best answer per criterion is kept. The list shows the sub-step (*judging part 2 of 3*), and
  **Pause** can stop between the steps, not only between CVs. Nothing already saved is asked again after a resume.
- Steps that are already done are not repeated: a CV that was read is not read again.
- Nothing restarts by itself. Only a click starts the model.
- The progress of a batch is saved in PostgreSQL by the `migrate` service's `python -m app.checkpoints`
  step, which runs after the database upgrade.

### How scores work

- Only the CVs you chose for a requirement are scored. A person's **combined** score takes the best
  answer to each criterion from those CVs.
- The score is calculated by the application, from 1 to 10. Must-have lines count three times as much
  as nice-to-have lines; a partial match counts half.
- A criterion that matches a listed skill needs no model. An answer is saved and reused when the same
  criterion appears again, ignoring case, spacing and punctuation. Similar wording is not treated as
  the same.
- A score marked **provisional** has criteria not checked yet. **Rate again** appears for a CV that
  failed or is not fully checked, for example after the AI gateway was unreachable or after the requirement
  was edited. You find it on the requirement's **Matches** page and in the **Ratings** table on the
  person's page, which both show why a rating failed.
- Scores support a person's decision, they do not make it.

### Limits

- Text PDFs only; scanned pages do not work. Up to 100 MB and 20 pages per file (both set in **Settings**),
  20 files and 200 MB per upload.
  An identical file is rejected.
- The worker runs one batch (or other job) at a time, in the order you started them. Inside a batch,
  CVs run side by side. A queued batch cannot be cancelled, only paused once it has started. A large
  batch delays anything started after it, including interview questions.
- To analyze a CV again, delete it and upload the file.
- Deleting a requirement also deletes its results and generated CVs. Deleting a person deletes their
  files, profile, results and CVs.

### Privacy

Uploaded files, profiles and vectors stay in this project's Docker volumes. CV text is sent to your
AI gateway address, so use a gateway you control, over HTTPS if it is not on your own network. Names,
email addresses, phone numbers and links are removed from the text before it is rated.

### If something fails

| Message or symptom | What to do |
|---|---|
| The stored API keys cannot be read | Enter the keys again in Settings (the secret key they were stored with has changed) |
| The AI gateway is not set up | In **Settings**, enter the gateway address and both keys, Save, then Reload settings |
| The AI gateway cannot be reached | Check the address and that this computer's Docker can reach it |
| The gateway does not offer the configured model | Start the model in the portal, grant it to the user, and check the chat and embedding model in **Settings** |
| The gateway refused the API key | Check the key belongs to the right service (chat vs embeddings) and its user has the model |
| The gateway's rate limit or quota is used up | Wait, or ask for a higher quota |
| The AI gateway took too long to answer | Raise the timeout (seconds) in **Settings**, Save, then Reload settings |
| The AI gateway is not answering right now | The gateway returned 502, 503 or 504. It is tried again up to 3 times, then the CV fails; use **Retry failed** later. A reply that takes longer than the gateway's own limit (often 5 minutes) also ends this way: use a faster model |
| The model's reply could not be understood | The model did not answer in the requested JSON shape. The application strips code fences, then asks once more with what was wrong and the exact shape. If it still fails, the model is the problem: small "thinking" models such as `qwen3:4b` often ignore the shape and spend minutes per CV. Choose an instruct model that follows structured output, in **Settings** |
| Settings are saved but nothing changed | Saving applies nothing. Press **Reload settings** |
| Reload settings says nothing was applied | Read the reason shown; fix it in **Settings**. Tick **Reload anyway** only if you know the gateway is just restarting |
| No text found | The PDF is scanned; upload a text PDF |
| A job stays **Queued** | Check `docker compose logs worker`. After an hour it can be started again |
| A batch says **Paused** or stays on one count | Press **Resume**. A batch the worker lost shows **Resume** an hour after it last moved |
| A batch **Finished with failures** | Read the reason on each failed CV, fix it (for example the gateway), then press **Retry failed** |

## Interview Management

Timed multiple-choice tests for hiring candidates and assessing staff: prepare documents, generate and
approve questions, add and assign participants, and open the test. They take it on the
[test portal](#test-portal) and see their rating at once.

1. **Upload** PDFs on **Documents**. Uploading only stores them.
2. **Vectorize** them: tick files and press **Vectorize selected**, or press **Vectorize all**. Each
   document shows **Not vectorized**, **Queued**, **Processing**, **Ready** or **Failed** with the reason.
3. **Link** documents to requirements, one document to several requirements or several documents to
   one. Press **Choose requirements** beside a document, or open **Interviews** and **Choose
   documents** beside a requirement. Tick, then **Save links**. A search or another page keeps the
   links it does not show. Requirements are added on **Requirements**.
4. After changing the embedding model in **Settings**, vectorize the documents again; they show **Not vectorized**.
5. **Generate questions:** open **Interviews**, press **Questions** beside a requirement, enter how
   many (1 to 50) and press **Generate**. The questions are spread over the requirement's must-have and
   nice-to-have lines and written from its linked, vectorized documents. Progress shows while it runs.
6. **Review** each draft: check the answer marked **Correct** against the quote and passage, then
   **Approve**, **Edit** or **Reject** it. Only approved questions will be used in tests. An approved
   question stays approved when you edit it.

7. **Add participants** on **Participants**: name, username, **Staff** or **Candidate**, and a password
   you type (at least 8 characters) or leave empty to have one generated. The password is shown only
   once. A username cannot be changed. Beside each participant you can edit, reset the password,
   disable or delete. Deleting also deletes their results.
8. **Assign** them: open **Interviews**, press **Participants** beside a requirement, tick the people and
   **Save participants**. Copy each person's **test link** and send it yourself; no email is sent. The
   links start with the portal address from **Settings**. Removing someone ends their link; assigning them again makes a new
   one.
9. **Set up the test:** open **Interviews**, press **Set up test** beside a requirement. Choose the
   number of questions (1 to 50), the time limit for the whole test (1 to 180 minutes) and the pass
   rating (1 to 10, starting at the requirement's pass score), **Save settings**, then **Open test**.
   Opening needs at least that many approved questions. **Close test** stops new starts.
10. **Participants** open their link, or the portal's address, and log in. They see **My tests**, press **Open**,
   read the instructions and press **Start**. All questions are on one page with a countdown. Each
   answer is saved when chosen, and the answers are submitted when the time runs out. Closing the page
   does not stop the clock; opening it again resumes. Marks, a rating out of 10 and **Passed** or
   **Not passed** show at once; correct answers are never shown to participants. One attempt, unless
   you allow another. Resetting a password, disabling
   or deleting an account signs the person out. A link only opens for the account it was made for.
   After 5 failed logins for one username from one address, or 50 from one address, logins are blocked
   for 15 minutes.

11. **Results:** open **Results** for every attempt, with marks, rating, pass or not, and time taken.
    **View** shows each question with the chosen and the correct option. **Allow another attempt** on a
    participant's latest finished attempt gives them one more. An attempt nobody finished is marked
    when its time has run out and someone looks at it. Results stay when a requirement is deleted;
    deleting a participant deletes theirs.

**How tests behave**

- Each attempt takes random approved questions and shuffles them and their options. Options that
  refer to each other, such as "All of the above" or "Both A and B", keep their written order.
- An attempt keeps its own copy of its questions, so later edits or deletions never change a result.
- Marks are the sum for correct answers, with none taken off. The rating is marks ÷ total × 10, to one
  decimal, and **Passed** means at or above the pass rating.
- The server holds the deadline and accepts answers up to 10 seconds after it. An attempt finished
  after the deadline shows **Time ran out**. The countdown takes the time left from the server again
  when the page comes back into view, such as after the computer slept.
- Under each question the page says **Saving…**, **Saved** or **Not saved**; a save with no answer
  after 8 seconds counts as not saved.
- Deleting a requirement closes its test; a running attempt is marked on the answers already saved.
- **Tests are proctored**, in the test portal and for staff. Before a test starts the page asks for the
  camera and the **entire screen**, then runs full screen. Leaving the test submits it at once: another
  tab or window, leaving full screen, or stopping the camera or screen share. The answers saved so far
  count, and the audit log records `test.violation` with the reason (`tab_hidden`, `window_blur`,
  `fullscreen_exit`, `camera_stopped` or `screen_share_stopped`). The checks run in the browser, so they
  deter and record rather than strictly enforce. Nobody watches the camera: it is shown only to the
  person taking the test.

**Read every question before approving it.** A question is kept only if its quote really is in a
document, but that does not prove the marked answer is right or the other options are wrong.

- Drafts that are incomplete, unsupported or repeated are discarded and counted, and the model is
  asked a few more times for what is missing. If you still get fewer than you asked for, the page says
  so; press **Generate** again for more.
- Deleting a document keeps its approved questions, marked **source removed**, and deletes its other
  questions.

- It needs both models on the [AI gateway](#connect-the-ai-gateway): embedding to vectorize, chat to
  write questions.
- Text PDFs only, with the same size and upload limits as CVs. A document may have up to 200 pages
  by default (**Settings**, File Management; `INTERVIEW_MAX_PAGES` in `.env` is only the first-start
  default). An identical file is rejected.
- After raising the limit, press **Reload settings**, then vectorize a failed document again.
- Document text is sent to the AI gateway address. Files and vectors stay in this project's Docker volumes.

### Test portal

Participants log in at https://localhost:8001 (or your `PORTAL_PORT`), a separate web page that has
none of the Admin's pages. It accepts participant accounts only, is given neither the Admin password
nor `ENCRYPTION_KEY`, and runs on its own Docker network with only the database and Redis.

**It uses the same database superuser and Redis password as the rest of the application.** Someone who
broke into the portal could:

- read and change everything in the database, including CVs (stored connection passwords stay
  encrypted), and run commands inside the PostgreSQL container;
- read and change everything in Redis, including Admin sessions and the queue of background jobs, so
  they could make the worker run jobs.

Separate, restricted database and Redis accounts for the portal are not set up yet. Open it only to
people and networks where that risk is acceptable.

### Use the portal on your local network

For a network you trust, without an HTTPS server. In `.env`, using this computer's network address
(`PORTAL_URL` is the first-start default; after the first Reload set the address in Settings instead):

```
PORTAL_BIND=0.0.0.0
PORTAL_URL=https://192.168.1.20:8001
```

Make the certificate for that address (`scripts/portal_cert.sh 192.168.1.20`), leave `PORTAL_PROXY_IPS` unset and run
`docker compose up -d` (needed for `PORTAL_BIND`). Others on the network open the portal address. Once you
have pressed **Reload settings**, change the portal address in [Settings](#settings-page), not in `.env`.

- **Passwords and pages cross the network in the clear**, so anyone able to watch the traffic can read
  them. Use HTTPS (below) on a shared or untrusted network.
- Docker opens the port past firewalls such as `ufw`. Do not forward it from your router.
- If this computer's address changes, update the portal address in Settings and send the new links. A fixed address in
  your router avoids that.

### Open the portal to other computers

The portal listens on this computer only until you change `PORTAL_BIND`. It serves HTTPS with the certificate in `certs/`
(self-signed unless you replace it). To put it behind your own HTTPS server instead:

1. Put an HTTPS server (a reverse proxy) in front of port `PORTAL_PORT`.
2. Set the portal address in Settings (or `PORTAL_URL` in `.env` before the first Reload) to the address
   participants use, such as `https://tests.example.com`, and set `PORTAL_COOKIE_SECURE=true` in `.env`.
3. If the HTTPS server runs on another computer, set `PORTAL_BIND` to the address of this computer
   that it connects to. Do not use `0.0.0.0` unless a firewall limits who reaches the port.
4. **Set `PORTAL_PROXY_IPS`** to the HTTPS server's address as the portal sees it:
   `172.31.250.1` for a server on this computer (`PORTAL_SUBNET_PREFIX` followed by `.1`), otherwise
   that computer's address. The server must send `X-Forwarded-For`. Without this every visitor looks
   like the server, so 5 wrong passwords from anyone block that username for everyone, and 50 block
   all logins, for 15 minutes. Set it only when such a server is in place, because the address it
   names may say where a visitor comes from.
5. Run `docker compose up -d`.

Leave the Admin page (`WEB_BIND`) on this computer.

## Staff Learning

Staff of the company learn and test themselves in the Admin app. Staff sign in on the same page as the
Admin, with the username and password the Admin gave them on the **Participants** page.

**Roles and what each sees**

| Role | Signs in at | Sees |
|---|---|---|
| Admin | The Admin app | Everything, plus the **Academy** dropdown (Analytics, Categories, Courses, Resources, Study materials, Staff progress) |
| Staff | The Admin app | Only their own menu: **Dashboard**, then an **Academy** dropdown (**My Learning**, **Course Catalog**, **Create Course**, **Resources**, **Reviews**, **Tests**, **My results**). No Admin page opens for them |
| Candidate | The test portal | Only their assigned tests. A candidate cannot sign in to the Admin app |

1. **Make someone staff:** on **Participants**, edit a candidate and choose **Staff** (or add the person as
   Staff). Changing the kind signs the person out of any session they had. Staff who are disabled or deleted are
   signed out on their next request.
2. **Requirements** group tests. Each test is for one requirement, and progress and study materials are
   grouped by it (there is no separate Domains section; it was removed on 2026-12-07).
3. **Tests:** staff see every test that is open, whether assigned to them or not (assigned ones first),
   and press **Start**. Staff can **retake without limit**. Each retake is a new attempt; earlier
   results never change.
4. **Review:** once an attempt is closed (submitted or timed out) staff see each question with their
   answer, the correct answer, and the passage and quote it came from. None of this is sent to the browser while the
   attempt is open.
5. **Dashboard:** tests taken, passed, average and best rating, and a card for each requirement the person has
   attempted with the best and latest rating and a small trend.
6. **Study materials:** documents are hidden from staff until the Admin ticks them on **Study
   materials** and presses save. Only documents linked to a test can be shown. Staff reach them from **Academy > Resources**,
   which still links to the **Study materials** page; the visible mark is checked on every download. On the same page a
   staff member adds a PDF file or a web link as a resource, edits, shares or deletes it, and downloads files. A
   resource is private until shared; shared ones show under **Shared by others** (read and download only), and
   unsharing takes effect on the next request. Files live in the `academy_files` volume. A resource used by a lesson of a
   **published** course also becomes readable by that course's readers, and goes private again when the course is
   unpublished or the lesson removed; a resource used by any lesson cannot be deleted (the page says why).
   **Academy > Create Course** lists your courses with their category and status (a coloured badge) and a **New course** form
   with a required **Category** picker; the edit page
   changes the title, category and description, adds, edits, reorders and deletes lessons (each a page written in the block editor), and **Submit**s the course for review (it needs at least one lesson) or **Withdraw**s it. Authors no longer
   publish directly. A course goes Draft, Submitted, In review, Approved; a reviewer or the Admin can also send it to
   Changes requested or On hold (feedback required), and the author sees the latest feedback on **Create Course** and the
   full history on the edit page (a timeline of every move, who made it and when). The edit page opens only while the
   course's status allows author edits (Draft, Changes requested, Unpublished); otherwise it is read-only. A course can
   be deleted only while it is editable, not in the Catalog, and has no learners. Other staff see only approved
   courses, in **Academy > Course Catalog** (author, description, lesson count), and open them read-only; any other
   course is 404 to everyone but its author and its assigned reviewers (the Admin uses the Admin pages). A course the Admin gave start and
   end dates (UTC, inclusive, either may be empty) shows in the Catalog and takes new enrolments only inside them; people
   already enrolled keep access. **Academy > Reviews** lists the courses the Admin assigned to you, with their
   author and status, each linking to the course page, where the buttons your role allows (Start review, Approve, Request changes, Put on hold, Resume review) are; the page says
   "No course is waiting for your review." when empty. A reviewer can read the course and download its resources while assigned. The Catalog also shows each course's learners and an **Enrol** button (or an **Enrolled**
   link). **Academy > My Learning** lists the courses you are enrolled in with their state (Enrolled, In progress, Paused
   or Completed), a progress bar and `done of total lessons`; **Open** shows the course and **Leave** unenrols you. On
   a course page you can **Start**, **Pause**, **Resume** or **Leave** (only the buttons valid for the current state
   appear) and mark each lesson **Mark done** or **Undo**; marking a lesson in an enrolled course starts it, and a
   paused course asks you to resume first. Completed is worked out, not stored: every lesson done in a course that has
   lessons. Leaving keeps your progress, so enrolling again restores it. You cannot enrol in your own course or in a
   course that is not available. If the Admin unpublishes a course you are in, you keep reading it and downloading its resources until you
   leave. A course with enrolled learners cannot be deleted (the page says why).
   - **Course outline**: the view and edit pages show a tree beside the content: **Course overview**, then lessons
     without a topic, then each topic with its lessons. Picking a lesson shows it, with **Previous** and **Next**; learners
     see a tick on finished lessons. Authors **Add topic**, rename, reorder and delete topics (only empty ones), and move
     a lesson by choosing its topic. Topics go one level deep. Upgrading needs migration `0028`.
   - **Lesson pages**: while editing, type on the page and press **/** or the **+** button to add a block: text, heading
     (or start a line with `#`, `##`, `###`), list, **Info**, **Warning**, **Success**, **Error**, image, video, code,
     resource (one of your own) or expand. Enter starts a new block; Shift+Enter a new line. **Save page** saves; leaving
     with unsaved changes warns you. Images are uploaded (PNG, JPEG, GIF, WebP, up to 5 MB), stored with the academy
     files and shown only to people who can open the course. Upgrading needs a rebuild (the editor is added to the
     image) and migration `0029`, which turns old notes and resources into page blocks.
   - **Videos**: the **Video** block uploads an MP4 or WebM file (up to 500 MB, with progress) or takes a YouTube or
     Vimeo link. Uploads live in the academy files volume, so it and its backups grow quickly; they are not converted, so
     use a codec browsers play (H.264 or VP9). Lesson pages may embed players from `youtube-nocookie.com` and
     `player.vimeo.com` only, and linked videos need internet access.
   - **Import from PDF**: on a course's edit page (before you pick a lesson), the **Import from PDF** card takes a PDF
     and fills the course in the background (a job on the worker, status shown on the page and refreshed every few
     seconds). A PDF with bookmarks gives topics (top-level entries) and lessons (their sub-entries; deeper entries become
     headings); one without bookmarks is read for a printed table of contents by the AI model, and failing that becomes a
     single lesson. Text becomes editable blocks (headings, paragraphs, lists, code) and large pictures are kept as
     images. If the AI model is configured, it tidies each section; if it is not, is unavailable, or changes the wording,
     that section keeps the plain conversion and the page says how many did. Limits: the upload limit (`MAX_UPLOAD_MB`),
     `ACADEMY_IMPORT_MAX_PAGES` pages (default 300), 100 topics and 500 lessons; scanned PDFs are not read (no OCR); one
     import at a time per course. The PDF is deleted when the import ends. Upgrading needs migration `0030`.
   **Ratings:** anyone who has enrolled in a course (even if they later left) can rate it from 1 to 5 stars with an
   optional comment on the course page, and can change the rating later (it cannot be removed); the course's author
   cannot rate their own course. The same learners can rate each resource used in one of the course's lessons, except
   resources they own. Everyone who can see a course sees its average (`4.3 (5)` or `No ratings yet`) on the course
   page and in the **Catalog**, and the author's **Resources** page has a Rating column. Comments and rater names are
   private to the author: the course's author sees them in a **Ratings** card on the course page, and a resource's owner
   sees them on the resource's edit page. Others get only averages. Comments are plain text, escaped (line breaks are not kept for now).
7. **Staff progress** (Admin): a list of staff with tests taken, passed, average, best and growth, and a page
   for each person with first, latest and change in rating, monthly averages, their requirements and every
   finished attempt. The **Dashboard** adds Staff Learning tiles (staff members, staff tests taken, staff passed,
   average rating this month) and the organisation's average rating by month, with no heading of their own: they follow the Academy section.
8. **Courses** (Admin): the person's page has a **Courses** card listing the courses they enrolled in with the
   author, their state (Enrolled, In progress, Paused, Completed or Left) and `done of total` lessons; with none it says
   "This person has not enrolled in any course yet." The data comes from the [Academy](docs/academy/design.md) through a
   contract, so Staff Learning never imports it.
9. **Academy courses** (Admin): **Academy > Courses** lists every course with its author, status (for example Draft, Approved
   or **Unpublished**, from the status table), lessons, learners and rating. A course's page shows its learners with state and progress,
   every rating comment with the rater's name (plain text, escaped; line breaks are not kept for now) and the lesson titles. The
   course page has four cards. **Review** shows the status and the moves open to the Admin, with one feedback box
   (required for Request changes, Put on hold and Unpublish): Start review, Approve, Request changes, Put on hold and Resume
   review, and, from Approved only the Admin can **Unpublish** (leaves the Course Catalog; learners already enrolled keep
   reading it; the author can only leave Unpublished by submitting again), **Put on hold** or, from Unpublished, **Republish**. **Reviewers** assigns and removes
   staff reviewers for the course (never its author). **Availability** sets the start and end dates ("The end date cannot
   be before the start date." and "Enter dates as year-month-day." are the errors). **History** is the timeline of moves.
   A move that is no longer allowed (for example because someone else acted first) shows a message on the page and changes
   nothing. Every move, reviewer change and date change is recorded in **Audit log** (for example "Submitted course for
   review", "Approved course", "Unpublished course", "Changed course dates", "Changed course reviewers"). Only the Admin can open these pages; staff get 403. The **Dashboard** has an Academy section with
   Courses, Published courses, Learners (enrolments not left) and Completions. The course domain tag was cancelled: the
   Academy's categories do that job.
10. **Categories and statuses** (Academy phase 7): every course has a category. Categories are data (table
   `academy_category`, one level of parent and child); the picker lists the active ones, a child as "Parent / Child", and a
   parent that has children is only a grouping, never selectable, even when all its children are inactive. A deactivated
   category stays on the courses that already have it but takes no new ones; an unknown, inactive or missing category
   shows "Choose an active category for the course." and keeps what you typed. Statuses are data too (table
   `academy_course_status`: key, label, badge tone, sort and the flags `in_catalog`, `author_can_edit`, `is_initial`);
   the seeded set is Draft, Submitted, In review, Changes requested, On hold, Approved and Unpublished, and the Catalog
   shows the courses whose status has `in_catalog`. Review (Academy phase 8): the moves between statuses are data too (table
   `academy_status_transition`: action, from status, to status, role `author`, `reviewer` or `admin`, feedback needed; 15 rows
   seeded), every move is stored in `academy_review_event` in the same step as the status change, and reviewers are assigned per
   course in `academy_course_reviewer`. The sidebar scrolls on a short window, with a thin scrollbar.
11. **Academy dropdown** (Academy phase 9, Admin only; staff get 403): the Admin sidebar has one dropdown, **Academy
   Management**, with three pages, and it stays open on any of them.
   - **Categories** (`/academy/admin/categories`) shows the category tree with each category's course count and
     state in the shared table (a sub-category is shown with a "— " before its name). The Admin adds a category in the form
     above the table; each row has icon-only actions: **Open** (the category's details page, where it is renamed),
     **Move up**, **Move down** and **Activate**/**Deactivate**.
     Rules: a name cannot be blank ("Enter a category name.") and must be unique among siblings, ignoring case ("A category
     with this name already exists here."); there are only two levels ("Choose a top-level category as the parent."); a
     parent that already has courses cannot get a first child ("This category already has courses, so it cannot be split
     into sub-categories."). Deactivating a parent also blocks its children and reactivating restores them. Categories are
     never deleted and cannot be re-parented. Each change is audited ("Added course category", "Renamed course category",
     "Moved course category", "Activated course category", "Deactivated course category").
   - **Courses** (`/academy/admin/courses`) is the course list with filters, which combine: **Search** (title,
     `q`), **Status** (`status`), **Category** (`category`), **Author** (`author`) and **Waiting for review** (`waiting=1`), laid out in one row (the shared `filter_bar` component) above the shared table with an icon-only **Open**
     action per row.
     "Waiting for review" uses the `awaiting_review` flag of the status table (seeded on for Submitted and In review), not
     the status names. On a course's page the Admin can **Delete course** (a button in the page header, which asks first); it is refused while anyone is enrolled ("Learners
     are enrolled in this course, so it cannot be deleted. Unpublish it instead."). A deleted course takes its lessons,
     progress, enrolments, ratings, review history and reviewers with it, and is audited as "Deleted course".
   - **Analytics** (`/academy/admin/analytics`) is read-only: tiles for Courses, In the catalog, Waiting for review,
     Learners, Completions and Average review time; courses by status; courses by category (courses without one appear
     under "No category"); new courses per week for the last eight weeks (weeks start on Monday, UTC); and the five courses
     with the most learners, with their completions. Average review time is the mean over every completed review, from a
     course entering a waiting status to the next move out of one; a resubmission restarts the clock, an author's
     withdrawal is not a review, and it shows "No reviews yet" when there are none. The bars are drawn with `<progress>`
     elements (the `bar_list` component of the shared UI kit) because the app's CSP blocks inline styles.

   - **The Admin's own courses**: **Add course** on the Courses page creates one (author "Admin"); lessons can use the
     Admin's resources, added under **Academy > Resources**. There is no review and no reviewers. The course page has
     **Edit**, **Publish**, **Unpublish** and **Delete course**; publishing needs at least one lesson. Once published
     (version 1), **Edit** works on a separate draft that nobody else can see: **Publish** applies it as the next
     version, **Discard changes** drops it. Enrolled learners move to the new version and keep their ticks on lessons
     that are still in it; removed lessons lose their progress and new ones start not done, so a completed course can
     show as in progress again. Staff courses are unchanged. Upgrading runs migration `0027` (the usual
     `alembic upgrade head`).

12. **Academy on the shared components** (Academy phase 10): the older Academy pages (Resources, Create Course and
   Edit course, Course Catalog, My Learning, the course page, Reviews and the Admin course page) now use the same
   building blocks as the Categories and Courses pages. Lists are the shared table with icon-only row
   actions (Open, Edit, Delete, Move up and down, Enrol, Leave, Remove, Mark done, Download; hover for the name);
   destructive actions ask for confirmation first; a refused action (for example deleting a resource a lesson uses)
   shows its reason as a toast message instead of reloading the page; ratings are a shared table, lesson progress
   is a `progress` bar. The review buttons (Approve, Request changes, ...) stay text buttons, because their words
   are the choice. Known follow-up: descriptions, lesson notes and rating comments no longer keep their line breaks
   (they show as one paragraph). New ui_kit pieces: `form_field` types `checkbox` and `file` plus the `accept` and
   `id` options (so several forms on one page keep unique ids), the `progress` component, and `Action.new_tab` for
   links that open in a new tab. The old `confirm` component is removed, since no form uses `data-confirm` any
   more.
13. **Add forms in the side panel:** the add and create forms open in the shared side panel (the same panel the
   Requirements page uses) from a button in the page header, so the lists stay short: **Resources** has *Add file*
   and *Add link*, **Create Course** has *Add course*, **Categories** has *Add category*, and **Edit course** has
   *Add lesson*; a lesson's *Edit* icon opens its form in the panel too. A refused save (a missing title, a
   category that is switched off, a file that is not a PDF) shows the reason inside the panel and keeps what you
   typed; a saved one closes the panel and shows the result with a notice. The details forms (course details,
   resource edit, category rename), the Admin forms and the rating form stay on their pages. A non-HTMX POST to
   these routes still gets the old 303 redirect.

Deleting a participant also deletes their attempts, so their staff progress goes with them.

The Admin's staff views and the organisation average include **enabled staff only**: disabling an account hides that person's
history from them, but the attempts are kept. A requirement's progress card appears only while the requirement still exists, while the
totals, growth and attempts table keep attempts of deleted requirements.

**Upgrading:** migrations 0016 and 0017 run automatically on upgrade. 0016 adds the passage, quote and document
name to stored questions; attempts made before it show **Source not recorded** in the review. 0017
created the domain tables. Migration 0023 (Academy) creates the category and status tables, seeds the seven statuses and a
"General" category, and maps every existing course onto a status and into General. Migration 0024 (Academy review) drops the
course `locked` flag (a locked course keeps its Unpublished status), adds the start and end dates, and creates the transition,
review event and reviewer tables with the 15 seeded moves; existing courses keep their status, so Approved ones stay in the Catalog.
Migration 0025 (Academy Management) adds the status flag `awaiting_review`, on for Submitted and In review. Migrations
0023-0026 run when the web container starts after `docker compose up -d --build`. 0024 drops the `locked` column and
Migration 0026 (Staff Learning) drops the two domain tables (`staff_domain` and `staff_domain_test`, so any subject
domains and their test groupings are deleted; tests, results and documents are untouched), so
**back up the database before you rebuild** (see the backup commands below).

## Add a database connection

Open **Connections**, choose **Add connection**, fill in the form, **Test connection**, then save.

- For a database on this computer use the host `host.docker.internal`. It must accept
  connections from Docker, not only from `127.0.0.1`.
- Encryption is verified by default. Choose another setting for a server without TLS.
- Use a database account that can only read.

## Settings

### Settings page

Open **Settings** in the menu (Admin only) to change the AI gateway, upload limits and the portal's
link address in the browser. Nothing here needs a Docker restart. It has three sections:

| Section | Values |
|---|---|
| API Management | Gateway address, chat API key, embedding API key, chat model, embedding model, timeout (5 to 3600 seconds), context size (2048 to 131072 tokens), CVs analyzed at the same time (1 to 32) |
| File Management | Largest upload (1 to 100 MB), most pages in a CV (1 to 200), most pages in interview material (1 to 1000) |
| Portal Management | Portal address (where test links start), and where the portal listens (shown only) |

- **Save** stores your changes as a draft and applies nothing. A notice says the saved changes are
  not applied yet.
- **Test connection** checks the saved values against the gateway: the chat model is offered for the
  chat key, and the embedding key returns 768 numbers for one short text. Each check sends one
  embedding request, which shows in the gateway's traffic. Save first; it does not use unsaved edits.
- **Reload settings** runs the same test first, then applies the saved values in the web app and the
  worker without a restart. If the test fails nothing is applied and the reason is shown, with a
  **Reload anyway** box for a deliberate override, for example while the gateway restarts. The web
  app uses new values on its next request; the worker on its next job, and a job already running
  finishes with the values it started with.
- If the embedding model changes, the page says to vectorize documents and CVs again. Nothing is
  marked or changed for you.

First start: the first time you open the page, it is filled from the `.env` values (the keys are
sealed in the database at once) and marked "Starting value from .env". Until the first Reload, `.env`
applies as before. After the first Reload the database wins, and later edits to those values in
`.env` are ignored.

The gateway address you type receives both API keys on every Test, Reload check and job, so enter only
an address you trust; an `http://` address sends the keys in clear text.

API keys are shown masked, with the last four characters, and are never shown back. Type a new key to
replace one; leave the box empty to keep it. If the stored keys cannot be read (`ENCRYPTION_KEY`
changed), the page says so and the keys must be entered again; the gateway is not set up until then.
They never fall back to the `.env` keys.

`PORTAL_BIND` and `PORTAL_PORT` are shown read-only. Docker fixes them when the container starts, so
change them in `.env` and run `docker compose up -d`. These stay in `.env` too: `SECRET_KEY`,
`DATABASE_URL`, `REDIS_URL`, `ADMIN_USERNAME` / `ADMIN_PASSWORD`, `ENCRYPTION_KEY` and
`ENCRYPTION_KEY_ID`.

### `.env`

The rest is in `.env`; [.env.example](.env.example) lists everything with its defaults. The `LLM_*`,
`MAX_UPLOAD_MB`, `MAX_PAGES`, `INTERVIEW_MAX_PAGES` and `PORTAL_URL` rows are first-start defaults,
changed afterwards in Settings.

| Setting | Purpose |
|---|---|
| `ADMIN_USERNAME`, `ADMIN_PASSWORD` | The Admin's sign-in |
| `WEB_BIND`, `WEB_PORT` | Where the Admin's web page listens |
| `PORTAL_BIND`, `PORTAL_PORT` | Where the test portal listens |
| `PORTAL_URL` | The address test links start with (first-start default; then in Settings) |
| `PORTAL_COOKIE_SECURE`, `PORTAL_PROXY_IPS` | For a portal behind HTTPS |
| `PORTAL_SUBNET_PREFIX` | The portal's Docker network, if `172.31.250` is already in use |
| `COOKIE_SECURE` | `true` (the default): the web pages use HTTPS |
| `IEMS_BASE_URL`, `IEMS_API_KEY` | The company's employee system for [Fetch profile](#fetch-a-profile-from-iems); empty switches it off |
| `IEMS_HOST`, `IEMS_HOST_IP` | Optional: a host name the web container cannot find in DNS (a local IEMS) and its address; empty for the live site |
| `ALLOWED_DB_HOSTS` | Optional list of database hosts that may be connected to |
| `LLM_URL` | Address of the AI gateway (first-start default; then in Settings) |
| `LLM_CHAT_KEY`, `LLM_EMBED_KEY` | API keys from the portal, one per service (secret; first-start defaults) |
| `LLM_CHAT_MODEL`, `LLM_EMBED_MODEL` | Model ids started in the portal and granted to the keys' user (first-start defaults) |
| `LLM_TIMEOUT`, `LLM_CONTEXT_SIZE` | Seconds to wait for a reply, and the model's context size (used to size prompts) (first-start defaults) |
| `ANALYSIS_CONCURRENCY` | CVs analyzed or rated at the same time, 1 to 32 (first-start default 2; then in Settings) |
| `MAX_UPLOAD_MB`, `MAX_PAGES` | Size of one PDF (1 to 100, default 100); pages in a CV (first-start defaults) |
| `INTERVIEW_MAX_PAGES` | Pages in an interview document (first-start default) |
| `ACADEMY_IMPORT_MAX_PAGES` | The most pages in a PDF imported into a course (1 to 2000, default 300) |
| `ACADEMY_FILES_DIR` | Folder for the PDF files staff add as Academy resources (default `/data/academy`, the `academy_files` volume) |

## Back up and upgrade

Back up the database and the uploaded files before an upgrade:

```bash
docker compose exec -T postgres pg_dump -U postgres resume_screener > ../backup.sql
docker compose cp web:/data/resumes ../resume-files-backup   # includes photos/, the IEMS photos
docker compose cp web:/data/interview ../interview-files-backup
docker compose cp web:/data/academy ../academy-files-backup
```

The copies contain personal data. Keep them out of the repository and delete them when no longer
needed.

Migration `0031` changes every table's key: the old text `id` is kept as `uuid` (unique, and what other tables and links
refer to) and a new integer `id` becomes the primary key, numbered in creation order. Nothing is dropped, so links and
sessions stay valid; the app still reads `uuid` as the row's `.id`. The page header shows a person's name, not their id.

Then, with the new code checked out, run `docker compose up -d --build`. The database is upgraded
automatically; text columns become `TEXT` and keep their data. The same step creates the tables LangGraph saves batch progress in. Upgrading from a version that rated CVs automatically **clears earlier scores**;
analyzed CVs and saved answers are kept, so choose the CVs again and press **Rate selected**.

## Test

Requires Python 3.12.

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -e shared/ui_kit -e shared/service_kit -e "shared/ai_kit[test]" -e "application[test]"
(cd shared/ui_kit && pytest) && (cd shared/ai_kit && pytest) && (cd application && pytest)
```

The tests use SQLite and need no AI gateway. An optional live test runs when `TEST_LLM_URL`, `TEST_LLM_CHAT_KEY`, `TEST_LLM_EMBED_KEY`, `TEST_LLM_CHAT_MODEL` and `TEST_LLM_EMBED_MODEL` are set. Browser script tests are skipped without Chrome or
Chromium. PostgreSQL tests (including the checkpoint tables) are skipped unless `TEST_PGVECTOR_URL` points to a **throwaway** database,
because they empty its tables:

```bash
docker run -d --rm --name rs-throwaway -e POSTGRES_PASSWORD=throwaway -p 127.0.0.1:55432:5432 pgvector/pgvector:pg16
export TEST_PGVECTOR_URL=postgresql+psycopg://postgres:throwaway@127.0.0.1:55432/postgres
(cd application && DATABASE_URL=$TEST_PGVECTOR_URL alembic upgrade head && pytest)
docker stop rs-throwaway
```

## Layout

| Path | Contents |
|---|---|
| `application/app/` | Sign-in wiring, menu, dashboard and worker |
| `application/app/modules/<module>/` | One module each (Data Management, Resume Builder, Interview Management, Staff Learning, Academy, Settings); modules never import each other |
| `shared/ui_kit/` | Reusable components, one folder each with its template, CSS and, where needed, script (the CSP blocks inline handlers and styles, so components use classes and `hx-` attributes only) |
| `shared/service_kit/` | Settings, logging, audit, login, web setup, data access and paging |
| `shared/ai_kit/` | Model client, PDF reading, text vectors, file storage, background jobs, and `graph/`: the batch kit (retry, pause, per-item workers, checkpoints, runner) |
| `docs/` | [Architecture](docs/architecture.md), and each module's design and plans. [Staff Learning](docs/staff_learning/design.md) is built; see the Staff Learning section above. The [Academy](docs/academy/design.md) (staff-made courses) is built through phase 10 (the menu, Resources, courses, enrolment with progress, ratings, Admin oversight, categories and statuses, the review workflow, and the Academy dropdown with category administration, course filters, delete and analytics, and the older pages moved onto the shared components) |
| `system_designs/` | System and data flow diagrams |
| `.claude/skills/git-workflow/` | Rules for commits, commit messages, branches and merges |
