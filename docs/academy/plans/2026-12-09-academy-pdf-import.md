# Academy PDF Import Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An author uploads a PDF on the course edit page; a background job fills the course with topics and lessons made of editable blocks, using the PDF's table of contents when it has one.

**Architecture:** A new package `courses/pdf_import/` reads the PDF in code (outline, text, pictures), converts text to blocks by plain rules, then asks the model to restructure each section into the existing block types. Everything is created through the existing `CourseService` (so edit rules, `content.parse` cleaning and audit apply). The work runs as job kind `academy.import` on the existing Celery worker, tracked by one `academy_import` row that the course edit page polls.

**Tech Stack:** Litestar + HTMX, SQLAlchemy/Alembic, `pypdf` (already in `ai_kit`), `ai_kit.llm.base.LanguageModel`, `ai_kit.jobs`, WeasyPrint (tests only, to make PDFs with bookmarks).

**Spec:** `docs/academy/design.md`, section "PDF import (2026-12-09)".

## Global Constraints

- Work only inside module `academy`, plus passing `queue`, `model`, `live` into `academy.build` from `app/installed.py`. No new dependency.
- Database string columns are `Text`, no `String(n)` (migration `0030`).
- UI uses only ui_kit components and the existing page patterns (`button`, `form_field` type `file`, `badge`, `job_progress`, `card`, `alert`); no inline styles or handlers (CSP).
- Limits: PDF size = `max_upload_mb`; pages = new setting `academy_import_max_pages` default 300; at most 100 topics and 500 lessons per import; one running import per course.
- Job kind is `academy.import`; the PDF file is deleted when the import ends.
- Every block goes through `courses/content.parse`; plain-conversion text is HTML-escaped before it becomes a block.
- Error codes (all added to `errors.MESSAGES`): `import_busy`, `unreadable_pdf` and `no_text` (already in `ai_kit.errors`; check and reuse), `not_pdf`, `too_large` (reuse), `import_too_big`.
- Commit messages end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. README.md is updated before the last commit.

## Review Focus

1. Bookmarks that are out of order, point past the last page, repeat a title or are blank → entries are sorted by page, clamped, blank ones dropped, nothing crashes (Task 2).
2. The model returns text with words dropped or invented, or invalid JSON/blocks → that section keeps the plain blocks and is counted (Task 4).
3. The model is not configured (`llm_url` empty) or errors on every call → import still finishes `done` with every section plain (Task 4, 6).
4. The course stops being editable mid-import (author submits it) → job ends `failed` with `not_editable`, keeping what was created, no exception escapes (Task 6).
5. Text in the PDF that looks like HTML/script (`<script>`, `<b onclick>`) → stored escaped, never as markup (Task 3).
6. The job is delivered twice → the second run does nothing (Task 6).

---

## File Structure

| File | Responsibility |
|---|---|
| `app/modules/academy/models.py` (modify) | `ImportJob` table class |
| `migrations/versions/0030_academy_import.py` (create) | `academy_import` table |
| `app/modules/academy/settings.py` (modify) | `academy_import_max_pages` |
| `app/modules/academy/repository.py` (modify) | `running_import`, `latest_import` |
| `courses/pdf_import/outline.py` (create) | `Entry`, `read_outline`, `PlannedTopic`, `PlannedLesson`, `plan` |
| `courses/pdf_import/convert.py` (create) | `plain_blocks`, `page_images` |
| `courses/pdf_import/clean.py` (create) | `Cleaner`, `contents_outline` (model steps) |
| `courses/pdf_import/service.py` (create) | `ImportService` (start, status, run) |
| `web/imports.py` (create) | controller: start + status region |
| `templates/academy_import_region.html` (create) | the status region and upload form |
| `academy_course_edit.html`, `__init__.py`, `services.py`, `errors.py`, `app/installed.py` (modify) | wiring |
| `tests/academy/pdf_fixtures.py` (create) | `make_pdf(html) -> bytes` with WeasyPrint |
| `tests/academy/test_import_*.py` (create) | tests per task |

---

### Task 1: Import record, setting and queries

**Files:**
- Modify: `app/modules/academy/models.py`, `settings.py`, `repository.py`
- Create: `migrations/versions/0030_academy_import.py`, `tests/academy/test_import_model.py`

**Interfaces:**
- Produces: `models.ImportJob(id, course_id, owner_id, filename, status, error_code, topics:int, lessons:int, plain:int, created_at, updated_at)`; `status` in `queued|processing|done|failed`. `Repository.running_import(course_id) -> ImportJob | None` (status queued/processing and not stale per `ai_kit.jobs.is_busy`); `Repository.latest_import(course_id) -> ImportJob | None` (newest). `AcademySettings.academy_import_max_pages: int = 300`.

- [ ] **Step 1: Write failing tests** in `test_import_model.py` using the `run` fixture: `test_latest_import_is_the_newest`, `test_running_import_ignores_finished_and_stale` (a `done` row and a `processing` row with `updated_at` two hours old give None; a fresh `queued` row is returned), `test_deleting_a_course_deletes_its_imports`. Add `ctx.imports`-free access via `ctx.repository`.
- [ ] **Step 2:** Run `cd application && python -m pytest tests/academy/test_import_model.py -q`; expect import error on `ImportJob`.
- [ ] **Step 3:** Add `ImportJob` (course_id via `owner("academy_course")` so it cascades; `updated_at` via `updated()`), the migration (copy the style of `0029`, revision `0030`, down `0029`, index on `course_id`, downgrade drops the table), the setting, and the two repository methods. Check `Repository.delete_course` still works with the cascade on SQLite; if cascade needs the explicit delete (look at how `Topic` rows are removed), delete import rows there too.
- [ ] **Step 4:** Run the tests; expect pass. Run `python -m pytest tests/academy -q` for no regressions.
- [ ] **Step 5:** Commit `feat: record PDF imports of a course`.

### Task 2: Read the outline and plan topics and lessons

**Files:**
- Create: `courses/pdf_import/__init__.py` (empty), `courses/pdf_import/outline.py`, `tests/academy/pdf_fixtures.py`, `tests/academy/test_import_outline.py`

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) Entry(title: str, level: int, page: int)` (level 1 = top, page is 0-based).
  - `read_outline(reader: pypdf.PdfReader) -> list[Entry]`: from `reader.outline`, flattened, titles stripped, blank dropped, page via `reader.get_destination_page_number`, clamped to `[0, len(pages)-1]`, stable-sorted by page, at most 600 entries (`Rejected("import_too_big")` beyond).
  - `@dataclass PlannedLesson(title: str, first: int, last: int, headings: list[tuple[str, int]])` and `@dataclass PlannedTopic(title: str, lessons: list[PlannedLesson])` (`title == ""` means lessons sit above the topics). `first`/`last` are inclusive 0-based page numbers; `headings` are deeper entries (title, level offset 1-3) to be shown as header blocks inside the lesson.
  - `plan(entries: list[Entry], page_count: int, fallback_title: str) -> list[PlannedTopic]`.
  - `make_pdf(html: str) -> bytes` in `pdf_fixtures.py` via `weasyprint.HTML(string=html).write_pdf()` (WeasyPrint writes `h1`-`h6` as bookmarks); pages break with `<div style="page-break-after: always">`.
- [ ] **Step 1: Write failing tests:** `test_bookmarks_become_entries` (PDF with h1 "Intro", h2 "Setup", h1 "Usage" on separate pages → three `Entry` with levels 1,2,1 and ascending pages); `test_no_bookmarks_gives_no_entries`; `test_blank_and_out_of_range_entries_are_dropped_or_clamped` (build `Entry` list directly for `plan`, and a reader with a fake `outline` for `read_outline` via a small stub class); `test_plan_two_top_levels_make_topics` (levels 1,2,2,1,2 → 2 topics; lesson page ranges end before the next entry); `test_top_level_without_children_becomes_topic_with_one_lesson` (when others have children); `test_flat_outline_gives_lessons_without_topics` (all level 1 → one `PlannedTopic("")`); `test_level_three_becomes_headings_of_its_lesson`; `test_no_entries_is_one_lesson_titled_like_the_file` (`fallback_title="guide"`, `first=0`, `last=page_count-1`); `test_plan_caps_at_100_topics_and_500_lessons` (raises `Rejected("import_too_big")`).
- [ ] **Step 2:** Run `python -m pytest tests/academy/test_import_outline.py -q`; expect import errors.
- [ ] **Step 3:** Implement per the signatures. Rules: topics only when at least two level-1 entries and at least one level-2 entry exist; a level-1 entry that precedes level-2 entries is the topic; a level-1 entry with no children in a guided course becomes `PlannedTopic(title, [PlannedLesson(title, ...)])`; pages before the first entry join the first lesson; a lesson's `last` is the page before the next entry that starts a new lesson or topic (at least `first`).
- [ ] **Step 4:** Run; expect pass.
- [ ] **Step 5:** Commit `feat: read a PDF's outline and plan the course from it`.

### Task 3: Convert text and pictures to blocks

**Files:**
- Create: `courses/pdf_import/convert.py`, `tests/academy/test_import_convert.py`

**Interfaces:**
- Produces:
  - `plain_blocks(text: str) -> list[dict]`: Editor.js blocks (`paragraph`, `header`, `list`, `code`) from extracted text. Wrapped lines inside a paragraph are joined with a space; a blank line starts a new paragraph; lines starting with `•`, `-`, `*`, `–` (list) or `1.`/`1)` (ordered list) become `list` blocks; an indented block (4+ spaces on every line) becomes `code`; a short line (≤ 80 chars, no final period, followed by a blank line, title-cased or upper-case) becomes `header` level 3. All text is `html.escape`d.
  - `page_images(reader: pypdf.PdfReader, first: int, last: int) -> list[tuple[bytes, str]]`: (data, content type) for each embedded picture on those pages that is PNG/JPEG data, at least 100x100 pixels, at most 20 per call and 5 MB each; anything pypdf cannot decode is skipped.
  - `text_of(reader, first: int, last: int) -> str`: the pages' text joined by blank lines, `\x00` removed.
- [ ] **Step 1: Write failing tests:** `test_wrapped_lines_join_into_one_paragraph`; `test_blank_line_splits_paragraphs`; `test_bullets_make_an_unordered_list` and `test_numbers_make_an_ordered_list` (assert `data["style"]` and item contents); `test_indented_block_is_code`; `test_short_title_line_is_a_heading`; `test_markup_in_text_is_escaped` (`"<script>x</script> & <b onclick=1>hi</b>"` → block text contains `&lt;script&gt;` and no `<script`); `test_every_plain_block_passes_content_parse` (`content.parse(json.dumps({"blocks": blocks}))` returns the same number of blocks); `test_text_of_reads_a_page_range` (two-page `make_pdf`); `test_page_images_skips_small_pictures` (a PDF with a 10x10 `<img>` gives `[]`; one with a 200x200 PNG data URI gives one JPEG/PNG).
- [ ] **Step 2:** Run `python -m pytest tests/academy/test_import_convert.py -q`; expect failures.
- [ ] **Step 3:** Implement the three functions; for images use `page.images` and `image.data`, sniff the type from the leading bytes (`\x89PNG`, `\xff\xd8`), read size from the `PIL` image only if Pillow is importable via pypdf (else skip the size test and check the byte length ≥ 1 KB).
- [ ] **Step 4:** Run; expect pass.
- [ ] **Step 5:** Commit `feat: turn PDF text into lesson blocks`.

### Task 4: Clean sections with the model

**Files:**
- Create: `courses/pdf_import/clean.py`, `tests/academy/test_import_clean.py`

**Interfaces:**
- Consumes: `ai_kit.llm.base.LanguageModel.generate(system, user, schema)`; `plain_blocks` from Task 3; `courses.content.parse`; `Entry` from Task 2; `settings.llm_context_size`.
- Produces:
  - Pydantic `Cleaned(blocks: list[CleanBlock])` where `CleanBlock(type: Literal["paragraph","header","list","code","info","warning","success","error"], text: str = "", level: int = 2, style: Literal["unordered","ordered"] = "unordered", items: list[str] = [])`.
  - `class Cleaner: def __init__(self, model: LanguageModel | None, context_size: int)`; `async def clean(self, title: str, text: str) -> tuple[list[dict], bool]` returns Editor.js blocks and whether the model produced them (`False` = plain conversion was kept). Splits `text` with `ai_kit.chunking.split(text, size=max(1500, context_size // 3))`, one `generate` call per piece, joins the blocks.
  - `async def contents_outline(model: LanguageModel | None, pages_text: list[str]) -> list[Entry]`: asks the model to list top-level and sub-entries from the first ten pages' text; `[]` when the model is None or fails; entries' page numbers come from matching each title against page text (first page containing it, else dropped).
  - Fidelity: `same_words(source: str, blocks: list[dict]) -> bool`: true when the lower-cased word multiset of the blocks differs from the source by less than 5 % (missing or extra words, ignoring punctuation and case).
- [ ] **Step 1: Write failing tests** with a stub model class whose `generate` returns a canned `Cleaned` or raises `ModelError("unavailable")`: `test_clean_uses_model_blocks_when_words_match`; `test_clean_keeps_plain_blocks_when_words_are_dropped` (stub drops a sentence → `(plain, False)`); `test_clean_keeps_plain_blocks_when_words_are_added`; `test_clean_keeps_plain_blocks_on_model_error`; `test_clean_without_a_model_keeps_plain_blocks` (`Cleaner(None, 8192)`); `test_clean_splits_long_text_into_several_calls` (count calls); `test_clean_output_is_escaped_and_parsed` (stub returns `text="<img src=x onerror=1> hi"` → no `<img` in stored JSON); `test_contents_outline_matches_titles_to_pages`; `test_contents_outline_without_model_is_empty`.
- [ ] **Step 2:** Run; expect failures.
- [ ] **Step 3:** Implement. System prompt (constant `SYSTEM`): restructure the text into the given block types, keep every word and the original order, do not summarise, translate or add anything, use `header` only for real headings, `code` for code, callouts only where the source says Note/Warning/Tip. Convert `Cleaned` to Editor.js dicts (list → `{"style", "meta": {}, "items": [{"content", "meta": {"checked": False}, "items": []}]}`; escape each text with `html.escape`), then run `content.parse` on the JSON to clean it; on `Rejected` keep plain.
- [ ] **Step 4:** Run; expect pass.
- [ ] **Step 5:** Commit `feat: let the model tidy imported sections`.

### Task 5: Service and job

**Files:**
- Create: `courses/pdf_import/service.py`, `tests/academy/test_import_service.py`
- Modify: `tests/academy/conftest.py` (add `imports` to the `run` context, with a stub model whose behaviour a test can set, and a recording queue)

**Interfaces:**
- Consumes: Tasks 1-4; `CourseService.add_topic(owner_id, who, course_id, title) -> Topic | None`, `add_lesson(owner_id, who, course_id, title, topic_id="", content="") -> Lesson | None`, `add_image(owner_id, course_id, data) -> str | None`; `ai_kit.jobs.submit/guarded/is_busy`; `ai_kit.pdf` is not used (the importer reads pages itself).
- Produces:
  - `class ImportService.__init__(self, repository, courses: CourseService, files: FileStore, queue: JobQueue, cleaner: Cleaner, max_mb: Callable[[], int], max_pages: Callable[[], int])`.
  - `async def start(self, owner_id: str, who: str, course_id: str, filename: str, data: bytes) -> ImportJob | None`: `None` when the course is not the owner's; raises `Rejected("not_editable")` (course not editable), `Rejected("import_busy")`, `Rejected("not_pdf")`, `Rejected("too_large")` (via `ai_kit.files.check_pdf`), `Rejected("unreadable_pdf")` / `Rejected("too_many_pages")` (open it once with `PdfReader`, decrypt with `""`, count pages). Saves the file under `files` by import ID, adds the row `queued`, calls `ai_kit.jobs.submit(queue, repository, row, "academy.import")`.
  - `async def latest(self, owner_id: str, course_id: str) -> ImportJob | None` (owner only).
  - `async def run(self, import_id: str) -> None`: the job handler. Does nothing unless the row is `queued` (this makes a second delivery harmless). Wrapped in `ai_kit.jobs.guarded`. Steps: read PDF, `read_outline`, if empty try `contents_outline` on the first ten pages' text, `plan`, then for each planned topic/lesson: `text_of`, `Cleaner.clean`, images as `image` blocks placed at the end of their lesson via `add_image` (a failed image is skipped), lesson headings from `PlannedLesson.headings` prepended as `header` blocks, `add_topic`/`add_lesson` through `CourseService`. Update the row's `topics`, `lessons`, `plain` counts after each lesson. A lesson whose text is shorter than 20 characters and has no images is skipped. If the whole PDF yields no text at all: fail with `no_text`. When a `CourseService` call raises `Rejected("not_editable")` the job ends `failed` with that code. The PDF file is deleted in a `finally`. Ends `done`.
- [ ] **Step 1: Write failing tests** (with `make_pdf` PDFs and the stub model/recording queue): `test_start_saves_row_queues_job_and_keeps_file`; `test_start_refuses_non_pdf_oversize_encrypted_and_too_many_pages` (parametrised on the code); `test_start_refuses_a_second_import_while_one_runs`; `test_start_for_someone_elses_course_is_none`; `test_start_refuses_a_course_the_author_cannot_edit` (submit the course first); `test_run_creates_topics_and_lessons_from_bookmarks` (h1/h2 PDF → expected topic and lesson titles in `courses.view`, lesson content has the page text, counts on the row, status `done`); `test_run_without_bookmarks_makes_one_lesson`; `test_run_uses_the_printed_contents_when_there_are_no_bookmarks` (stub model returns an outline); `test_run_without_a_model_still_finishes_with_plain_sections` (`plain` equals lessons); `test_run_marks_failed_when_the_pdf_has_no_text` (`no_text`); `test_run_stops_when_course_stops_being_editable` (make the stub model submit the course on its first call; row `failed`/`not_editable`, already-created lessons remain); `test_second_delivery_does_nothing` (run twice, lesson count unchanged); `test_file_is_deleted_after_success_and_failure`; `test_import_keeps_pictures_as_image_blocks` (PDF with a 200x200 image).
- [ ] **Step 2:** Run `python -m pytest tests/academy/test_import_service.py -q`; expect failures.
- [ ] **Step 3:** Implement as specified. Titles go through the existing limits by truncating to 200 characters and replacing blank with "Untitled" before calling `CourseService`. Use `asyncio.to_thread` for `PdfReader` work so the worker's loop is not blocked.
- [ ] **Step 4:** Run; expect pass; then `python -m pytest tests/academy -q`.
- [ ] **Step 5:** Commit `feat: import a PDF into a course in the background`.

### Task 6: Wire the module and the web page

**Files:**
- Create: `web/imports.py`, `templates/academy_import_region.html`, `tests/academy/test_import_web.py`
- Modify: `app/modules/academy/__init__.py` (`build(settings, resources, *, exams, queue, model=None, live=None)`; build `ImportService`; pass `jobs={"academy.import": imports.run}`; add audit action `"course.import": "Imported PDF into course"`; add `imports` to `Services`), `services.py`, `errors.py` (messages: `import_busy` "An import is already running for this course.", `import_too_big` "This PDF has more topics or lessons than one import allows.", `unreadable_pdf`, `no_text`, `not_pdf`, `too_large`, `too_many_pages`: reuse `ai_kit.errors.message` if they exist there, else add), `app/installed.py` (pass `queue=queue, model=model, live=live` to `modules.academy.build`), `templates/academy_course_edit.html`, `web/__init__.py`/`__init__.py` (register the controller), `presenters/courses.py` (an `import_summary(row) -> tuple[str, str]` returning label and tone like the interview region's `summary`).

**Interfaces:**
- Consumes: `ImportService.start/latest` (Task 5); `model_client` pattern from `interview_management/container.py:54` for the model (`LiveGatewayClient(lambda: live.current().gateway)` when `live`, else `gateway_client(settings)`), `live.view(settings)` for live limits.
- Produces: `POST /academy/courses/{course_id}/import` (multipart field `pdf`; answers `go()` back to `…/edit?notice=import_started`, a refusal via `refused()` for HTMX or re-render `_edit` with `message(code)`); `GET /academy/courses/{course_id}/import/status` returns the region (polls every 3 s with `hx-trigger="every 3s"` only while `queued`/`processing`; when it finishes it answers `HX-Refresh: true` so the outline reloads). Edit-page notice `import_started`: "The PDF is being imported. The lessons appear here as they are made."

- [ ] **Step 1: Write failing tests** (real app via the `web`/`sam` fixtures like `test_courses_web.py`; use the stub queue the app is built with and call `run` directly): `test_import_button_and_form_show_for_an_editable_course` (and are absent for a non-editable course and for a reader); `test_upload_queues_the_job_and_shows_progress`; `test_upload_of_a_text_file_is_refused_with_its_message`; `test_status_region_polls_while_running_and_stops_when_done`; `test_status_reports_counts_and_plain_sections_when_done` (e.g. "Created 2 topics and 5 lessons. 1 section kept its original text."); `test_status_shows_the_failure_message`; `test_someone_elses_course_is_404`; `test_import_creates_an_audit_entry`; `test_worker_registers_the_job_kind` (`installed.job_handlers(build_modules(...))` contains `academy.import`).
- [ ] **Step 2:** Run `python -m pytest tests/academy/test_import_web.py -q`; expect failures.
- [ ] **Step 3:** Implement the wiring and the controller. In the template add an "Import from PDF" card on the no-lesson-selected view of the edit page (inside `{% if course.editable %}`), holding the region and a `form_field` of type `file` (`accept=".pdf"`) in a multipart form with the CSRF token, styled like the existing Details card. Reuse `job_progress`, `alert`; no new CSS.
- [ ] **Step 4:** Run the new tests, then `python -m pytest -q` (whole suite) and the template scanner `tests/academy/test_shared_components.py`.
- [ ] **Step 5:** Commit `feat: add Import PDF to the course editor`.

### Task 7: Docs, README and end-to-end check

**Files:**
- Modify: `README.md`, `docs/academy/design.md` (add an "As built" paragraph: final limits, error codes, anything that changed), `system_designs/academy/data_flow.drawio` (add the import flow: upload → `academy_import` row → Celery `academy.import` → pypdf outline/text → model per section → `CourseService` → topics/lessons)
- Test: manual run

- [ ] **Step 1:** Update README's Academy section: *Import PDF* on the course editor, what it reads, the fallback behaviour, the limits, and that the model settings (Settings page / `.env`) control the AI cleaning.
- [ ] **Step 2:** Update the design's "As built" paragraph and the data-flow diagram.
- [ ] **Step 3:** Run `docker compose up --build` (or the project's run skill), sign in as the admin, create a course, import a multi-chapter PDF with bookmarks, then one without; confirm topics and lessons appear, the status ends "done", and a lesson is editable. Report what was and was not checked.
- [ ] **Step 4:** Run `python -m pytest -q` from `application/`; expect all pass.
- [ ] **Step 5:** Commit `docs: document the PDF import`.
