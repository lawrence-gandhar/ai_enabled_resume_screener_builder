# Academy: design

Dataflow: [system_designs/academy/data_flow.drawio](../../system_designs/academy/data_flow.drawio)

Status: the six original phases are built (menu, resources, courses, the catalog, enrolment, progress, ratings and Admin oversight). The revision of 2026-12-04 (categories, dynamic statuses, Admin review and management) is awaiting your approval. The course domain tag is no longer planned; categories replace it.

## Context
[Staff Learning](../staff_learning/design.md) lets staff take tests and watch their growth. The Academy adds a learning management system on top: staff write courses and share resources, other staff enrol, learn at their own pace, and rate what helped. It replaces the earlier idea of an "Academic" module with admin-made courses: here staff are the authors.

## Decided by you
- The staff menu item "Study materials" becomes **Academy**, a dropdown: **My Learning**, **Course Catalog**, **Create Course**, **Resources** (and, from phase 8, **Reviews**).
- **My Learning** lists the courses the staff member enrolled in. **Course Catalog** lists approved courses created by other staff. **Create Course** is where staff write courses; it also lists the staff member's own courses with the status of each. **Resources** lists the files the staff member uploaded for others to read; they can be attached to the courses the staff member created.
- Staff can start, pause, resume and unenrol from a course, and watch their progress in it.
- Enrolled staff can rate the course and its resources.
- From the revision of 2026-12-04, a course is reviewed before it goes live: the author submits it, the Admin or an assigned reviewer approves it, and only then does it reach the Course Catalog. This replaces "no Admin approval".
- A course is an ordered list of lessons (a note, a file or a link). Progress is lessons done divided by lessons in the course.
- It is built phase by phase.

## Approaches
| Approach | Trade-off | Result |
|---|---|---|
| **A. Course with ordered lessons** | A little more to build; real progress, pause and resume, and meaningful Admin numbers | **Chosen** |
| B. Course as a bag of resources | Quickest; staff mark a whole course complete, so progress is shallow | Rejected |
| C. Full authoring (modules, quizzes, certificates) | Too large for one design; can be added later on top of A | Later phases |

## Behaviour
Items marked (my call) were chosen by the builder and need your approval with this design.

### Module and menu
- A new module `academy` holds the courses, lessons, resources, enrolments and ratings. It does not import other modules. `staff_learning` keeps tests and study materials. (my call)
- The sidebar gains a collapsible group, so Academy shows as a dropdown with four items (five from phase 8); the group stays open when any item in it is the current page. (my call)
- The existing admin-chosen study materials (documents from Interview Management) stay available and appear in **Resources** as "From the Admin". The old Study materials page is replaced by Academy. (my call)

### Resources
- A resource is a PDF file or an external link, with a title and a short description. Other file types and video come later. (my call)
- The owner can edit and delete it. Deleting a resource that is used in a lesson is refused until it is removed from the lesson. (my call)
- A resource is private to its owner until it is attached to a published course or marked **Shared** in Resources. Downloads check this on every request. (my call)

### Courses
- A course has a title, a description and a status (Draft or Published). Only the author edits it. Draft courses never show in the Course Catalog.
- Lessons are ordered and can be moved. A lesson is a note (text), a resource (file or link), or both.
- Editing a published course is allowed. Completed lessons stay counted; a new lesson lowers the percentage until done. (my call)
- Unpublishing hides the course from the Course Catalog. Enrolled staff keep access to it. (my call)
- Deleting a course that has enrolments is refused; the author unpublishes it instead. (my call)

### Learning
- **Course Catalog:** published courses by other staff, with the author, lesson count, average rating and number of learners. Enrol starts in the state "Enrolled".
- States: Enrolled, In progress, Paused, Completed. **Start** moves Enrolled to In progress; opening a lesson marks it in progress; **Pause** and **Resume** switch between In progress and Paused; the last lesson done sets Completed. (my call)
- **Unenrol** removes the course from My Learning. Progress and rating are kept, so enrolling again restores them. (my call)
- Staff mark each lesson done themselves. Pausing keeps progress; there is no clock. (my call)
- **My Learning** shows each enrolled course with its state and a progress bar; the course page shows lesson by lesson progress.

### Ratings
- An enrolled staff member (or one who unenrolled after enrolling) can rate a course and each resource used in it from 1 to 5 with an optional comment, and change their own rating later. Authors see the average and the comments, with the rater's name. (my call)
- Staff cannot rate their own course or resource.

### Admin
- Menu group **Academy** (Admin), built in phase 6: one flat page listing all courses with author, status, learners and average rating, where the Admin can unpublish or republish (a `locked` flag on the course). The revision below replaces it with the Academy dropdown. (my call)
- The Admin's page for a person shows the courses that person enrolled in, their state and progress. This fills the Courses placeholder from Staff Learning, through a contract, not an import. (my call)
- The Admin dashboard gains courses, learners and completions. (my call)
- Admin does not create courses; staff do. (my call)

### Domains
The course domain tag is not built and is no longer planned: the Academy's categories do that job, and Staff Learning's Domains section was removed on 2026-12-07 (see its design).

## Revision 2026-12-04: categories, dynamic statuses, review, the Academy dropdown
Items marked (my call) need your approval with this revision.

### Renames
- **Created Courses** becomes **Create Course** and **Catalog** becomes **Course Catalog**, in the menu, page titles and this document.

### Categories
- Two levels: parent and child, kept by the Admin. A course picks a child, or a parent that has no children, when it is created.
- A category can be activated or deactivated. A deactivated category, and for a parent all its children, accepts no new courses. Existing courses keep their category and stay visible. (my call)

### Statuses are data
- Statuses live in the table `academy_course_status`, never in an enum. Each has a key, label, tone (one of the badge tones), sort order and the flags `in_catalog`, `author_can_edit`, `is_initial` and `active`. Code reads the flags, never a status name. (my call)
- Allowed moves are rows in `academy_status_transition`: action, label, from status, to status, and who may do it (author, reviewer, Admin). The Admin can add statuses later. (my call)
- Seeded: Draft, Submitted, In review, Changes requested, On hold, Approved, Unpublished. In existing data `draft` becomes Draft, `published` becomes Approved, and a `locked` course becomes Unpublished, so nothing leaves or enters the catalog by the migration. (my call)
- Every move is recorded in `academy_review_event` (who, action, from, to, feedback, time). Staff see this timeline on their own courses.

### Review
- Staff see the status and the latest feedback of every course they created, on Create Course.
- The author submits a Draft, or withdraws a submission. A status with `author_can_edit` off, such as Submitted or In review, locks the author's edits. (my call)
- The Admin assigns other staff as reviewers. A reviewer opens the course, gives feedback, and approves it or requests changes. A reviewer cannot review their own course. Only the Admin deletes, unpublishes, puts on hold, sets dates or assigns reviewers. (my call)
- The Admin sets a start and end date, the availability window. The course shows in the Course Catalog and accepts enrolment only inside it; staff already enrolled keep access. No status changes by itself. (my call)
- Delete is Admin only and refused while the course has enrolments; the Admin unpublishes it instead. (my call)

### Admin Panel: Academy dropdown
- **Analytics:** courses by status and category, new courses per week, submissions waiting for review, average review time, top courses by learners and completions. (my call)
- **Categories:** create, rename, reorder, activate and deactivate parent and child categories.
- **Courses:** audit list with filters; approve, unpublish, hold, give feedback, delete, assign reviewers, set dates. It replaces the flat Admin Courses page; the learner and rating detail stays.
- The Admin menu can show a module's items as a dropdown, the way the staff menu already does. (my call)

### Phase 8: the review workflow in detail
Decided with you: until phase 9 builds the Academy dropdown, the review pages live on the Admin's existing course page and on a new staff menu item. Everything else here is my call and needs your approval.

- **Moves are data.** `academy_status_transition` holds one row per action, starting status and role: action key, label, from status, to status, role (`author`, `reviewer` or `admin`) and whether feedback is required. Code never names a status; a move is allowed only when a row matches the course's current status and the person's role. (my call)
- **Seeded moves:**
  - Author: **Submit** (Draft, Changes requested or Unpublished → Submitted; the course needs at least one lesson); **Withdraw** (Submitted → Draft).
  - Reviewer and Admin: **Start review** (Submitted → In review); **Approve** (Submitted or In review → Approved); **Request changes** (Submitted or In review → Changes requested, feedback required); **Put on hold** (Submitted or In review → On hold, feedback required); **Resume review** (On hold → In review).
  - Admin only: **Put on hold** (Approved → On hold, feedback required); **Unpublish** (Approved → Unpublished, feedback required); **Republish** (Unpublished → Approved).
- **Roles.** The Admin holds every Admin and reviewer move on any course. A reviewer is a staff member the Admin assigned to that course; they may use reviewer moves on it only, and the author can never be assigned. The author uses author moves on their own course only. (my call)
- **Every move is logged** in `academy_review_event` (course, who, action, from, to, feedback, time) in the same transaction as the status change. A move is applied only if the course is still in the status it was started from, so two people acting at once cannot both succeed; the second is refused. (my call)
- **Edit lock.** Editing the course or its lessons needs `author_can_edit` on the course's status. Authors can delete a course only while its status has `author_can_edit` on and `in_catalog` off and nobody is enrolled; the Admin's delete is built in phase 9 (see Phase 9 detail). (my call)
- **The `locked` flag is retired** in this phase: Unpublished is now a status the author can only leave by submitting again. The authors' direct Publish and Unpublish buttons are gone. (my call; the design had put this in phase 9)
- **Reviewers and visibility.** An assigned reviewer can read the course, and download the resources its lessons use, while they are assigned. (my call)
- **Dates.** The Admin sets an optional start and end date on the course page. The end must not be before the start. A course is available when its status has `in_catalog` and today (UTC) is inside the window; an empty date is open-ended. Course Catalog and new enrolments use this; staff already enrolled keep access. (my call)
- **What staff see.** Create Course shows each course's status and the latest feedback; the edit page shows the full timeline and the Submit or Withdraw button. The new staff menu item **Reviews** lists the courses assigned to the signed-in person, with their status; it is shown to all staff and says "No course is waiting for your review." when empty. (my call)
- **What the Admin sees.** The course page gains Review (action buttons and one feedback box), Reviewers (assign and remove), Availability (start and end date) and History (the timeline). The list page no longer has inline Unpublish and Republish buttons; the actions live on the course page. (my call)
- **Audit.** Every move, reviewer change and date change is written to the audit log. (my call)
- **As built.** Audit labels: "Submitted course for review", "Withdrew course", "Started course review", "Approved course", "Requested course changes", "Put course on hold", "Resumed course review", "Unpublished course", "Republished course", "Changed course dates", "Changed course reviewers". A date that is not year-month-day shows "Enter dates as year-month-day."; an end before the start shows "The end date cannot be before the start date.". A refused move (the course changed status first, or the role may not make it) re-renders the page with a message and HTTP 200, and changes nothing.

### Phase 9: the Academy dropdown in detail
Decided with you: the dropdown with Analytics, Categories and Courses; categories activate and deactivate; the Admin audits, deletes, approves, unpublishes, holds, gives feedback, assigns reviewers and sets dates. Everything else here is my call and needs your approval.

- **Menu.** The Admin sidebar shows one dropdown, **Academy**, with **Analytics**, **Categories** and **Courses** (replacing the flat Courses item). A module names its Admin dropdown the way it names its staff one; the shared sidebar already renders dropdowns, so only the product wiring grows. The dropdown opens on any of its pages. All pages need `manage_academy`. (my call)
- **Categories** (`/academy/admin/categories`): the tree with each category's course count and state. The Admin can add a parent, add a child under a parent, rename, move up or down among siblings, and activate or deactivate. Layout (revised after review): an Add category card, then the shared table with icon-only row actions (Open, Move up, Move down, Activate or Deactivate); rename lives on a details page (`GET` and `POST /academy/admin/categories/{id}`); row actions answer with an HTMX redirect carrying `?notice=`. Rules: names are not blank and are unique among siblings, ignoring case; only two levels, so a child cannot take children; a parent that already has courses of its own cannot get a first child, because it would stop being selectable (the message says so); deactivating a parent also blocks its children, as in phase 7, and reactivating restores them. Categories are never deleted, only deactivated, because courses refer to them. Re-parenting is not offered. Every change is audited. (my call)
- **Courses** (`/academy/admin/courses`, the existing address): the audit list with filters: title search, status, category, author and "waiting for review". It shows author, category, status, availability, lessons, learners and rating. Review, reviewers, dates, history, learners and comments stay on the course page from phase 8. The list uses the shared table and form fields (the waiting filter is a select, `waiting=1`). The course page gains **Delete course** (a header button with an HTMX confirm), Admin only, refused while anyone is enrolled (the message says to unpublish instead), which also removes its lessons, reviewers, history and ratings, and is audited. (my call)
- **Waiting for review is data.** `academy_course_status` gains the flag `awaiting_review`, seeded on for Submitted and In review; code reads the flag, never the name. Migration 0025 adds it. (my call)
- **Analytics** (`/academy/admin/analytics`), read-only: tiles for courses, in the catalog, waiting for review, learners, completions and average review time; courses by status; courses by category; new courses per week for the last eight weeks (week starts Monday, UTC); the five courses with most learners, with completions. Counts come from queries, not from loading every course. Rating figures appear on the course pages as before. (my call)
- **Average review time:** the mean time from a course entering a status flagged `awaiting_review` to the next event that moves it to a status that is not, ignoring moves made by the course's author (a withdrawal is not a review). Courses still waiting are left out; shown as "No reviews yet" when there are none. (my call)
- **Bars, not a chart library.** The breakdowns are rows with a proportional bar, in a new ui_kit component `bar_list` with its own folder and CSS. (my call)
- **As built.** Audit labels: "Added course category", "Renamed course category", "Moved course category", "Activated course category", "Deactivated course category"; the Admin's delete reuses "Deleted course". Category refusals: "Enter a category name.", "A category with this name already exists here.", "Choose a top-level category as the parent.", "This category already has courses, so it cannot be split into sub-categories.". Delete refusal for the Admin: "Learners are enrolled in this course, so it cannot be deleted. Unpublish it instead." (the author sees the same sentence without "Unpublish it instead."). Courses filter query parameters: `q`, `status`, `category`, `author`, `waiting` (`1`). Analytics average review time is the mean over every completed review: a review starts when a course enters a status with `awaiting_review` and ends at the next move out of one, a resubmission restarts the clock, a move by the author (a withdrawal) is ignored, and open reviews are left out; courses with no category appear under "No category". The bars in `bar_list` are `<progress>` elements, because the app's CSP blocks inline styles.

### Phase 10: the older Academy pages on the shared components
Decided with you (2026-12-05): the Academy pages built in phases 2 to 8 still hand-roll tables, buttons and forms; they move onto the shared components, as the phase 9 pages now are. Behaviour, addresses, rules and permissions do not change. Everything else here is my call and needs your approval.

- **Rule.** A page uses only the ui_kit components and the page patterns of the Categories pages (`academy_admin_categories.html`, `academy_admin_category.html`): `table` with icon-only `Action` cells (open, edit, delete, move up and down, enrol, leave, remove, mark done, download), `form_field` and `form_actions` in a `card`, a details page for editing, header buttons (`btn btn-light ui-button`) for page-level actions such as Delete, `badge` for every status, `empty_state` when empty. No hand-written tables, no inline styles or handlers (the CSP blocks them), no raw badge spans. (my call)
- **Row actions** that change data become `Action(post=..., target=..., confirm=...)`; their routes answer with `redirect(...)` (HX-Redirect) or `refused(...)` the way the Categories routes do, instead of a 303 from a plain form. Plain forms that carry fields (add, save, upload) stay forms. (my call)
- **Gaps in the shared components, filled once and reused:** (my call)
  - `form_field` learns two field types, `checkbox` and `file`, for the "shared with other staff" tick, resource upload and link fields.
  - A `progress` component (a `<progress value max>` with its caption, like `bar_list`) replaces the lesson progress bar that used an inline style.
  - The rating form is a `form_field` select and textarea inside `form_actions`; no new component.
  - The review buttons (Approve, Request changes, ...) are text buttons in `form_actions`, because their words are the choice; they use the shared `btn ui-button` classes.
- **Page by page:** Resources and Resource edit; Create Course and Edit course (lessons table with icon actions, Delete as a header button); Course Catalog; My Learning; the course page (enrol, mark lesson done, undo, resource open and download, rating); Reviews; the Admin course page (learners table, reviewers table with a remove action, assign and dates forms); the remaining pieces of the Courses pages were done in the phase 9 fix.
- **Not changed:** routes, rules, permissions, data, and what each page shows. `post_button` and `data-confirm` stay only if a page still needs them after the move; unused macros and the unused `confirm.js` are removed. (my call)
- **As built.** `form_field` gained the types `checkbox` and `file` and the options `accept` and `id` (ids make several forms on one page unique); a `progress` component (`<progress>` with its caption) replaced the inline-styled lesson bar; `Action.new_tab` opens a link in a new tab. Row-action routes answer with `redirect()` (HX-Redirect) or `refused()` (a toast) when the request comes from HTMX: enrol, leave, start, pause, resume, mark done, undo, lesson delete, reviewer remove, resource delete, course delete, assign and dates (these two are `hx-post` forms) and the review moves. `web/learning.py` (`_refuse`, `_done`) deliberately keeps dual mode, so a hand-made non-HTMX POST still gets the old 303 or the re-rendered page; only the lesson `/move` plain branch was removed. Forms that carry fields and are not HTMX (add, save, upload, rate) stay plain forms. The resource edit page lists ratings in the shared `comments_table`, so `academy_actions.html` keeps only `move_form`. Known limitation: table cells and fields do not keep line breaks, so multi-line descriptions, notes and comments show as one paragraph (follow-up). The `confirm` component and its `data-confirm` form handling were removed because no form uses them; the countdown's own `[data-confirm]` click handler stays. `test_shared_components.py` scans every Academy template for hand-written markup.

### Phase 10 follow-up: add forms in the side panel
Decided with you (2026-12-05): all add and create forms open in the shared offcanvas (`#panel`, the one the Requirements page uses) from a button in the page header; no new component. Resources: *Add file* (`GET /academy/resources/file/new`) and *Add link* (`/link/new`); Create Course: *Add course* (`GET /academy/courses/new`); Categories: *Add category* (`GET /academy/admin/categories/new`); Edit course: *Add lesson* (`GET /academy/courses/{id}/lessons/new`) and a lesson's Edit icon (`GET .../lessons/{lesson_id}/edit`, replacing the `?lesson=` inline card). The panel is one template, `academy_panel.html`, filled by the `panel()` helper in `web/common.py`; the existing POST routes keep their URLs, fields and rules. A refusal re-renders the panel (HTTP 200, reason in an alert or on the field, typed values kept); a save answers `go()`: HX-Redirect for an HTMX post, the old 303 for a plain one. The lesson panels are author-only and refuse a locked course with the usual message. Details forms, Admin forms, the rating form and the filter form stay on their pages. (my call on the dual-mode answer: it keeps hand-made posts working.)

### Sidebar
- The sidebar scrolls when its menu is longer than the screen, with a very thin custom scrollbar, built once in the shared sidebar component so the Admin and staff menus both get it.

## Rules for data
- Database text columns are `TEXT` with no length limit. IDs come from `new_id`. No foreign key to other modules' rows (participants, documents); staff are referred to by participant ID.
- A rating or progress record is never silently reset; unenrol only marks the enrolment inactive.
- Files are stored by ID in their own folder with the existing `FileStore`; PDFs are checked with `check_pdf`; the existing upload size limit applies.

## Security
- Staff pages require a new staff permission for the Academy; staff can only change what they own.
- Course, lesson and resource ownership is checked on the server on every request, not only in the menu.
- A resource download checks owner, shared flag or attachment to a published or enrolled course each time.
- Link resources open in a new tab with `rel="noopener noreferrer"`; only `http` and `https` links are accepted. (my call)
- Notes are plain text, escaped on output.

## Phases
1. **Menu and module shell:** Academy dropdown, empty pages, module registered.
2. **Resources:** upload and link, edit, delete, share, download.
3. **Courses:** create, lessons, attach resources, publish; Create Course and Course Catalog.
4. **Enrolment and progress:** enrol, start, pause, resume, unenrol, mark lessons done, My Learning.
5. **Ratings:** course and resource ratings with comments.
6. **Admin:** course list and unpublish, learner progress on the person page, dashboard numbers.
7. **Categories and statuses:** category and status tables, migration, category picker, status shown to staff, renames, scrolling sidebar.
8. **Review workflow:** transitions, submit, withdraw, review actions, feedback, event log, reviewers, edit lock, availability dates, the Reviews menu item and the review cards on the Admin course page (detail in the Revision section).
9. **Academy dropdown:** the Admin dropdown (Analytics, Categories, Courses), the `awaiting_review` status flag, Admin delete; replaces the flat Admin Courses page (detail in the Revision section).
10. **Shared components:** the older Academy pages (phases 2 to 8) rebuilt on the shared table, form and badge components (detail in the Revision section).
Later: quizzes (reusing the test engine), certificates, video, other file types.

11. **Admin courses and versions** (2026-12-07, detail below).

Each phase gets its own plan and works on its own.

## Admin courses and versions (2026-12-07)
Decided by you: the Admin creates courses; they need no review; the Admin publishes, unpublishes, deletes and modifies them; a modification carries a version and is not available until published; on publishing, enrolled learners move to the new version.

| Approach for versions | Trade-off | Result |
|---|---|---|
| **Learners move to the new version** | One live version; a completed course can drop back to in progress | **Chosen by you** |
| Learners finish the version they started | Stable progress; several versions to keep | Rejected |

Builder's calls:
- The Admin owns courses and resources under the owner ID `admin`, using the same editor and Resources page as staff.
- Changes to a published course are held in a second `academy_course` row (`draft_of`), whose lessons remember the lesson they copy (`origin_id`). Publishing updates the live rows in place, so lesson IDs and progress survive. Old versions are not kept; `version` is a counter and the history lists each publish.
- Versions apply to Admin courses only. Delete is still refused while anyone is enrolled.

## Course outline (2026-12-07)

A course is `Course > Topic > Lesson`, one level of topics; a lesson may have none and then sits above the topics.
`academy_topic` holds course, position and title; `academy_lesson.topic_id` is empty for none and `position` orders
lessons within their topic. The view and edit pages show the outline beside the content (`content_tree` component);
`?lesson=<id>` picks a lesson. A topic is deleted only when empty. An Admin draft copies the topics, and publishing
replaces the live topics with the draft's. 
## Lesson pages (2026-12-07)

A lesson's content is Editor.js JSON in `academy_lesson.content`, replacing `note` and `resource_id` (migration `0029`).
`courses/content.py` checks every block and cleans inline formatting with `nh3` on save; pages are rendered on the
server (`block_content` component). `academy_lesson_resource` mirrors the resource blocks so resource access, "in use"
and ratings can be queried. `academy_image` records uploads; a draft's pictures belong to the live course and are
deleted with it. The editor page alone gets a per-response style nonce in its content security policy, and
`block_editor_nonce.js` tags the styles Editor.js adds. Editor.js files come from npm in the Dockerfile.

## Videos (2026-12-07)

A `video` block holds an uploaded address (`/academy/videos/<id>`) or a YouTube or Vimeo link kept in one standard form;
the player address is built from it, so nothing else can be embedded. Uploads (MP4, WebM, 500 MB, on their own route)
share `academy_image` and its folder with pictures, are copied to disk in pieces, and are served with byte ranges to
people who can open the course. Only lesson pages add `frame-src` for the two players to the security policy.

## PDF import (2026-12-09)

**Why.** Writing a course lesson by lesson is slow. An author uploads a PDF and gets the course content filled in; a
complete guide also gets its topics and lessons from its table of contents. The author then edits the result.

**Goals.** Content of the PDF shows as normal, editable lesson blocks; a guide's contents become topics and lessons;
an import never ends empty or breaks the course. **Non-goals.** Scanned PDFs (no OCR), tables as real tables, a preview
or approval step before creating (may come later if bad outlines are common), re-importing into existing lessons.
**Anti-goal.** Silently losing or inventing text.

**Approaches.** (1) Background import that fills the course directly; (2) the same with an outline preview first;
(3) import inside the upload request. **Chosen: 1** (decided with the owner, 2026-12-09): it copes with long guides
and the outline is easy to fix in the editor afterwards. 3 would time out once the AI step is added. The owner also
chose the plain-text conversion *and* AI cleaning together.

**Flow.** *Import PDF* on the course edit page (author only, course editable, same rules as adding a lesson) takes one
PDF, checked with `check_pdf` and the upload limit, saved in the academy files folder by ID. A row in
`academy_import` (course, status `queued`/`processing`/`done`/`failed`, error code, counts) is queued with
`ai_kit.jobs.submit` as job kind `academy.import`; the page shows its status and refreshes until it ends. The worker:
1. **Outline.** PDF bookmarks give entries (title, level, start page). Without bookmarks, the model reads the
   printed contents page; without that, the whole PDF is one lesson titled like the file.
2. **Mapping.** With two or more top-level entries, each becomes a topic and its sub-entries become lessons (a
   top-level entry without sub-entries: see the rule below). Deeper levels become
   headings inside their lesson. A flat or missing outline gives lessons without topics.
3. **Text.** `pypdf` extracts each entry's page range; pictures large enough to matter are kept as `image` blocks
   (stored like editor uploads).
4. **Blocks.** Plain conversion makes headings, paragraphs, lists and code blocks by simple rules (joined wrapped
   lines, bullets, numbers, indented code). Then, section by section (sized to `llm_context_size`), the model
   restructures the text into the existing block types through `LanguageModel.generate` with a schema. Its output
   goes through `courses/content.parse` like anything the editor sends, so nothing unsafe is stored. If the model is
   not configured, fails, or its text differs too much from the source (words dropped or added), that section keeps
   the plain conversion.
5. **Create.** Topics and lessons are added as sections finish, so a failure leaves what was done. The import row
   records counts and any sections that kept plain text; the page lists them.

**Rule for top-level entries with no children** when others have children: it becomes a topic holding one lesson of the
same title. (my call, keeps every lesson inside a topic in a guided course)

**Limits (my calls).** The PDF may not exceed the academy upload limit and `max_pages` is raised for imports (own
setting, default 300); at most 100 topics and 500 lessons per import; an encrypted or textless PDF fails with a
clear reason (`unreadable_pdf`, `no_text`). The import is refused while another import of the course is running.
The uploaded PDF is deleted when the import ends.

**Where.** Module `academy` only: `courses/pdf_import/` (outline, convert, clean, service), the job handler registered
with the module like the other job kinds, a route and a panel on the course edit page using existing ui_kit
components (`form_field` file type, `badge`, `progress`), migration `0030`, tests beside the others. No new dependency.
`docs` and README are updated with the change.

**As built.** `academy_import` (migration `0030`) holds the row (`who` is the audit label; `plain` counts lessons that
kept the plain conversion); job kind `academy.import`; setting `ACADEMY_IMPORT_MAX_PAGES` (default 300). The model comes
from the same live gateway settings as the other modules (`LiveGatewayClient`), and the prompt size follows
`llm_context_size`. A section the model changed by more than 5 % of its words keeps the plain blocks. A top-level entry
whose first sub-entry starts on a later page gets a lesson of its own title for the pages before it. Deeper bookmarks
are applied by turning a paragraph whose text equals the bookmark into a heading, so no text is duplicated. The status
card on the edit page polls `GET /academy/courses/{id}/import/status` and reloads the page (HX-Refresh) when the job
ends; the start route is `POST /academy/courses/{id}/import` (field `pdf`). Audit label: "Imported PDF into course"
(the topics and lessons it makes are also audited as "Changed lessons"). Messages added: `import_busy`,
`import_too_big`.

## Left to the builder
Page layout with ui_kit components (new components, such as the dropdown group and a rating control, get their own folder and CSS); permission names; migration numbering (next after 0024); table names.

## Not in this design
Quizzes, certificates, video and non-PDF uploads, per-category workflows, multi-step approvals, email notices.
