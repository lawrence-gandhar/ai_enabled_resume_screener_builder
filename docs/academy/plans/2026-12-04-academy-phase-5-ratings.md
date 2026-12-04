# Academy phase 5: ratings and comments

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Staff who enrol in a course can rate it, and the resources used in it, from 1 to 5 with an optional comment. Everyone sees averages; authors also see the comments with the rater's name.

**Architecture:** The `academy` module gains one table (`academy_rating`, migration 0021), a `RatingService`, rating forms on the course page, an average column in the Catalog and the author's Resources, and the authors' comment lists. Eligibility reads enrolments (any state) and lessons; no other module is involved.

**Tech Stack:** Litestar, SQLAlchemy, hand-written Alembic migration, Jinja, ui_kit macros, pytest.

**Spec:** [docs/academy/design.md](../design.md), section "Ratings" and phase 5 of "Phases".

## Global Constraints
- TEXT columns for strings (`stars` is an Integer); IDs from `service_kit.columns.new_id`; the rater is a participant ID stored as plain text. One rating per rater per target: unique `(rater_id, target_kind, target_id)`; `target_kind` is `"course"` or `"resource"`; saving again replaces the stars and comment.
- Stars are whole numbers 1 to 5, else `Rejected("bad_stars")`; the comment is optional, trimmed, plain text, escaped on output (line breaks kept with the same approach as lesson notes).
- Who may rate a **course**: a participant who has an enrolment in it in any state (including `unenrolled`), and who is not its author. Who may rate a **resource**: a participant with an enrolment (any state) in a course that has a lesson using that resource, who is not the resource's owner; the course id is part of the route, so the lesson link is checked. Anyone else gets `None` from the service and 404 from the web layer. The learner id always comes from the session.
- Averages (shown to everyone who can see the course or resource): the mean in tenths, rounded half up, shown as `4.3 (5)`, or `No ratings yet`. Comments and rater names are readable only by the author of the target (the course's author, the resource's owner).
- Rater names come from `ExamGateway.staff_members()`, else "Former staff member".
- Modules never import each other; the Academy imports only `app.module`, `service_kit`, `ui_kit`, `ai_kit`. Escape all output; every POST form carries the hidden `_csrf_token`.
- README updated; the owner wants the phase in ONE commit (implementers commit per task, the controller squashes); linear history; Sonnet-only subagents.
- Baseline: ui_kit 97, ai_kit 114 (2 skipped), application 982 (12 skipped). Existing tests change only where this plan says so.

## Review Focus
- An author cannot rate their own course or resource; a participant who never enrolled cannot rate (404); one who enrolled and later left still can, and can change their rating.
- Resource ratings cannot be forged for a resource that is not in the given course, or through a course the rater never joined; the stars and the course/resource ids are never trusted from the form beyond what the route and eligibility check allow.
- 0, 6, empty and non-numeric stars are refused with a message and nothing is saved; saving twice leaves one row with the new values.
- Only the author sees comments and rater names; another reader of the same page sees averages only (no comment text in the HTML).
- Averages round half up correctly and handle one rating and none; the Catalog shows them for each course.
- A comment with markup is escaped; line breaks survive.
- Migration 0021 upgrades and downgrades cleanly; deleting a course removes its course ratings, and deleting a resource removes its resource ratings.

## Rulings
- **Own ratings are changeable but not removable** (design says "change", not "delete").
- **Audit:** `rating.save` "Saved rating"; target is the course or resource title, actor label is the rater's name as before.
- **Where comments appear:** the course author sees the course's comments on the course page; a resource owner sees a resource's comments on the resource's edit page. Phase 6 gives the Admin a view.
- **Deleting** a course also deletes its course ratings and the resource ratings given through it are left (the resource may be used elsewhere); deleting a resource deletes all its ratings.

---

### Task 1: Table and `RatingService`

**Files:**
- Create: `application/app/modules/academy/ratings/__init__.py`, `ratings/service.py`, `application/migrations/versions/0021_academy_ratings.py`
- Modify: `application/app/modules/academy/models.py` (add `Rating`), `repository.py`, `errors.py`, `courses/repository` queries inside `repository.py` (`delete_course` removes the course's course ratings), `resources/service.py` (`delete` removes the resource's ratings), `application/tests/test_startup.py` (0021 up/down), `application/tests/academy/conftest.py` (a `RatingService` fixture)
- Test: `application/tests/academy/test_ratings.py`

**Interfaces:**
- Produces model `Rating(id, rater_id, target_kind, target_id, stars, comment, created_at, updated_at)` table `academy_rating` with the unique constraint above and an index on `(target_kind, target_id)`.
- Produces repository queries: `rating(rater_id, kind, target_id) -> Rating | None`; `ratings_for(kind, target_id) -> list[Rating]` newest first; `rating_totals(kind, target_ids: list[str]) -> dict[str, tuple[int, int]]` (sum of stars, count); `lesson_uses(course_id, resource_id) -> bool`; `delete_ratings(kind, target_id)`.
- Produces in `ratings/service.py`: `average(total: int, count: int) -> str` (e.g. `"4.3"`; half up; `""` when `count == 0`) and `text(total, count) -> str` (`"4.3 (5)"` or `"No ratings yet"`); frozen dataclasses `Summary(total: int, count: int)` with property `text`, and `Comment(rater_id: str, stars: int, comment: str, when: datetime)`; and `RatingService(repository, audit)`:
  - `async def can_rate_course(rater_id, course_id) -> bool`; `async def can_rate_resource(rater_id, course_id, resource_id) -> bool`
  - `async def rate_course(rater_id, who, course_id, stars, comment) -> Rating | None`; `async def rate_resource(rater_id, who, course_id, resource_id, stars, comment) -> Rating | None` (both: `None` when not eligible; `Rejected("bad_stars")` for bad stars, checked after eligibility)
  - `async def mine(rater_id, kind, target_id) -> Rating | None`
  - `async def summaries(kind, target_ids) -> dict[str, Summary]` (every id present, count 0 when unrated)
  - `async def comments(owner_id, kind, target_id) -> list[Comment] | None` (`None` unless `owner_id` owns the course or resource)
- Messages added to `errors.py`: `bad_stars` "Choose 1 to 5 stars."
- Changes: `delete_course` (repository) also deletes `delete_ratings("course", course_id)`; `ResourceService.delete` also removes the resource's ratings (before the row, same transaction pattern as the other deletes).

- [ ] **Step 1: Write the failing tests** in `test_ratings.py`, one behaviour each:
  - `test_average_rounds_half_up_and_handles_none` (parametrize: (0,0)→"" and "No ratings yet", (5,1)→"5.0", (13,3)→"4.3", (7,2)→"3.5", (9,2)→"4.5", (14,3)→"4.7")
  - `test_an_enrolled_learner_can_rate_a_course_and_saving_again_replaces_it` (one row, new values)
  - `test_a_learner_who_left_the_course_can_still_rate_and_change_the_rating`
  - `test_the_author_and_a_participant_who_never_enrolled_cannot_rate_a_course`
  - `test_bad_stars_are_refused_and_nothing_is_saved` (0, 6, -1)
  - `test_a_resource_can_be_rated_through_a_course_that_uses_it`
  - `test_a_resource_cannot_be_rated_by_its_owner_nor_through_a_course_without_a_lesson_for_it_nor_without_enrolment`
  - `test_summaries_count_every_id_including_unrated_ones`
  - `test_only_the_owner_gets_the_comments` (course author and resource owner; others `None`)
  - `test_deleting_a_course_removes_its_ratings_and_deleting_a_resource_removes_its_ratings`
  - `test_rating_is_audited_with_the_actor_label`
  - In `test_startup.py`: `test_upgrading_to_head_creates_the_academy_rating_table` (to `0021`, columns, unique constraint, index, downgrade to `0020`).
- [ ] **Step 2: Run** `cd application && ../.venv/bin/python -m pytest tests/academy tests/test_startup.py tests/test_text_columns.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the model, migration `0021` (style of `0020_academy_enrolments.py`, `down_revision = "0020"`), repository queries, message, `RatingService` and the two delete changes. Use `repository.enrolment(learner_id, course_id)` (any state) for eligibility.
- [ ] **Step 4: Run** the same command. Expected: PASS; then all of `tests/academy`: PASS.
- [ ] **Step 5: Commit** as `feat: store Academy ratings` with the attribution line the session gives; README is left to Task 2.

### Task 2: Rating pages, wiring, docs

**Files:**
- Create: `application/app/modules/academy/web/ratings.py` (`RatingController`), `presenters/ratings.py`
- Modify: `academy/services.py` (add `ratings: RatingService`), `academy/__init__.py` (build, audit label, register), `web/courses.py` and `presenters/courses.py` (course page context; Catalog rating column), `web/resources.py` and `presenters/resources.py` and `templates/academy_resources.html` (My resources rating column) and `templates/academy_resource_edit.html` (comments for the owner), `templates/academy_course.html` (rating forms, averages, author's comment list), `templates/academy_catalog.html` (Rating column), `README.md`, `docs/academy/design.md` (status), `docs/architecture.md` only if needed
- Test: `application/tests/academy/test_ratings_web.py`

**Interfaces:**
- Consumes: `RatingService` (Task 1); `CourseService.view`; `EnrolmentService`; helpers in `academy/web/common.py`; `post_button` and other macros in `academy_actions.html`.
- Produces routes, all guarded `require(Permission.USE_ACADEMY, "academy")`, rater resolved by `me` (`None` for the Admin: 404):
  - `POST /academy/courses/{id}/rate` (fields `stars`, `comment`); `POST /academy/courses/{id}/resources/{rid}/rate` (same fields). Success redirects 303 to `/academy/courses/{id}?notice=rated`; notice text "Your rating is saved."; bad stars re-render the course page with "Choose 1 to 5 stars." and status 200 (non-numeric stars count as bad); not eligible: 404. Register them so they do not collide with the learning controller's generic `/courses/{id}/{action}` routes (static `rate` routes win; add a test).
  - Course page: shows the course average (`text`); an eligible rater sees a form (stars select 1–5, comment textarea) prefilled with their rating; each lesson that uses a resource shows the resource's average and, for an eligible rater of that resource, a form; the course's author sees a **Ratings** card listing the course's comments (name, stars, comment, date) and, for each resource in the course that the author owns, its comments too; other readers never receive comment text.
  - Catalog: a Rating column with the average text; My resources: a Rating column; resource edit page (owner): list of comments for that resource.
  - Audit label `{"rating.save": "Saved rating"}`.

- [ ] **Step 1: Write the failing web tests** in `test_ratings_web.py`, using the fixtures and helpers of `test_learning_web.py` (staff `sam` author, `kim` learner, a third `lee`, the CSRF post helper, an Admin sign-in):
  - `test_an_enrolled_learner_rates_a_course_and_sees_it_on_the_page_and_in_the_catalog` (average text on course page and Catalog)
  - `test_rating_again_changes_it_and_the_average`
  - `test_a_learner_who_left_can_still_rate`
  - `test_a_participant_who_never_enrolled_and_the_author_get_404_when_rating_a_course`
  - `test_bad_or_missing_stars_show_a_message_and_save_nothing` (0, 6, "x", missing)
  - `test_a_learner_rates_a_resource_used_in_the_course_and_the_owner_sees_the_comment_on_the_resource_page`
  - `test_a_resource_rating_cannot_be_forged_through_the_wrong_course_or_for_a_resource_not_in_it` (404)
  - `test_the_author_sees_comments_with_names_but_other_readers_see_only_averages` (the comment text appears for `sam`, never in `lee`'s or `kim`'s page except kim's own form value)
  - `test_comments_are_escaped_and_keep_line_breaks`
  - `test_the_rate_routes_are_not_shadowed_by_the_generic_learning_routes` (a POST to `/courses/{id}/rate` by an eligible learner saves a rating, and an unknown action still gives 404)
  - `test_rating_routes_need_a_sign_in`
  - `test_the_admin_gets_404_on_rating_routes`
  - `test_rating_appears_in_the_audit_log_with_its_label`
- [ ] **Step 2: Run** `cd application && ../.venv/bin/python -m pytest tests/academy -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the controller, presenters, templates and wiring; follow `web/learning.py`, `web/courses.py` and their templates; keep handlers thin; reuse `post_button`/progress macros where they fit.
- [ ] **Step 4: Run** the full suites: ui_kit, ai_kit, and the application suite once in the background (`-p no:warnings > /tmp/app-suite.txt`, about four minutes; read the tail). Expected: ui_kit 97, ai_kit 114 (2 skipped), application 982 plus the new tests, 12 skipped, no failures.
- [ ] **Step 5: README and docs.** README: ratings and comments, who can rate, who sees comments, averages in the Catalog; the Academy row; design status "Phases 1 to 5 built".
- [ ] **Step 6: Commit** as `feat: let staff rate Academy courses and resources` with the attribution line the session gives. Report the commit and test counts.
