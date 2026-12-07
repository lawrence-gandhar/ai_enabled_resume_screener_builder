# Staff Learning: design

Dataflow: [system_designs/staff_learning/data_flow.drawio](../../system_designs/staff_learning/data_flow.drawio)

Status: draft for approval. No product code is written until this is approved and a detailed plan is written from it.

Note (2026-12-07): the Domains described in the body below were removed; see "Revision 2026-12-07: Domains removed" at the end. The body is kept as the history of the original design.

## Context

Staff are part of the same organisation as the Admin. They need their own area to take tests, check the questions after a test, download study material, retake as often as they like, and watch their progress per domain. Tests and results already exist in [Interview Management](../interview_management/design.md); this module adds the staff side on top and does not change any stored result.

The Academy (staff-made courses) is built; see [its design](../academy/design.md). It is not designed here; this design only kept a clean place for it to attach.

## Decided by you
- Admin and staff share one app and one sign-in. The role gives each its own menu, permissions and dashboard.
- The Admin turns a person from candidate into staff, and assigns tests to staff.
- Staff can see tests that are running and take any of them, assigned or not.
- Staff retake as many times as they want. Earlier results never change.
- A domain is a subject or a requirement.
- This is a new module, `staff_learning`. The attempt stack stays in `interview_management`; `staff_learning` reaches it only through `ExamGateway` (see Reuse).
- Candidates stay on the isolated test portal.
- The Admin monitors each staff member's progress and overall growth, including courses taken and learning completed from the learning portal (the person page shows their courses from the [Academy](../academy/design.md)).

## Approaches
| Approach | Trade-off | Result |
|---|---|---|
| **A. New module `staff_learning`** | A little more wiring now; domains live apart from tests, so Academic can attach later | **Chosen** |
| B. Grow `interview_management` | Quickest start; the module becomes very large and Academic would attach to it | Rejected |
| C. Separate Docker service | Cleanest isolation; duplicates sign-in and database access for one organisation | Rejected |

| Where staff sign in | Trade-off | Result |
|---|---|---|
| **Staff join the admin app** | Candidates (outsiders) never reach the admin app; staff reach only their own pages through role checks | **Chosen** |
| Everyone in the portal | The portal would need the Admin password and encryption key | Rejected |
| Two apps, one sign-in page | You asked for no separate portal | Rejected |

```
Admin ─┐
Staff ─┴─→ web :8000 (one sign-in, role decides menu) ─┐
Candidates ─→ portal :8001 (unchanged, assignment links) ─┴─→ PostgreSQL, Redis
staff_learning ──ExamGateway (app/module.py)──→ interview_management (attempts, marking, running tests, documents)
```

## Behaviour

Items marked (my call) were chosen by the builder and need your approval with this design.

### Sign-in and roles
- One sign-in page. It tries the environment Admin first, then enabled participants of type Staff. A Candidate account is refused here; candidates use the portal. (my call)
- Admin sees the whole current menu. Staff see only: Dashboard, Tests, My results, Study materials.
- Staff cannot open any Admin address; the server refuses it, not only the menu.
- Admin changes a participant's type between Candidate and Staff on the existing participant page. This takes effect on the next request. (my call)

### Domains
- Every requirement is a domain automatically. The Admin can also create subject domains (name, short description) and put tests under them. A test can belong to its requirement domain and to any number of subject domains. (my call)
- Deleting a subject domain removes only the grouping, never tests or results. (my call)
- Academic will later refer to domains by their ID.

### Staff pages
**Dashboard.** Tests taken, tests passed, average rating, best rating, and one card per domain the staff member has attempted: attempts, latest, best, and a small trend of ratings by date. Domains with no attempt are not shown. An Admin's dashboard stays as it is today.

**Tests.** All running tests. A test is running when it is open and has enough approved questions, the existing rule. Assigned tests are marked and listed first. Each row shows the domain, number of questions, time limit, and the staff member's attempts and best rating. **Start** begins an attempt; if one is already in progress, it resumes.

**Taking a test.** Same as today: all questions on one page, answers saved when chosen, the server holds the deadline, closing the browser does not stop the clock.

**Retakes.** Unlimited and immediate. Each retake is a new attempt with its own random questions drawn from the approved set (the set may repeat questions; there is no guarantee of fresh ones). (my call)

**My results.** All attempts, newest first, per test. Each is read-only.

**Review.** After an attempt is submitted (or timed out), staff see each question, their answer, the correct answer, and the source passage and document. Before submitting, no correct answers are ever sent. This changes the Interview Management rule that participants never see correct answers, for staff only; candidates are unchanged. (my call)

**Study materials.** Per domain, a list of the linked documents with a **Download** button. The Admin decides which documents are visible to staff; none are visible until marked. (my call)

### Admin pages (menu group "Staff Learning")
- **Domains:** create, rename, delete subject domains; choose their tests.
- **Study materials:** mark documents visible or hidden to staff.
- **Staff progress:** a read-only list of staff: tests taken, passed, average, best, and growth (latest rating minus first, and the trend by month). Opening a person shows what that person sees (summary, a card per domain, every attempt) plus the growth chart. (my call)
- **Overall growth:** the Admin dashboard section shows staff count, tests taken, and the organisation's average rating by month, so growth across all staff is visible. (my call)
- **Courses and learning completed:** a "Courses" section on each person's page lists the person's courses with state and progress. The [Academy](../academy/design.md) supplies the data through its own contract; with none it says the person has not enrolled in any course yet. (my call)
- Assigning tests and changing participant type reuse the existing Participants pages.

### Marks and rating
Unchanged: marks are the sum for correct answers, rating is marks ÷ total × 10 to one decimal, passed at or above the pass rating.

## Rules for data
- Database text columns are `TEXT` with no length limit.
- A result is never edited. A retake only adds a new attempt. The only change to an old attempt remains closing one that timed out.
- A new migration adds `passage`, `quote`, `document_id` and `document_name` to the stored attempt questions, filled for new attempts only. Older attempts show "source not recorded". (my call)
- New tables: domain, domain membership (test to domain), and a per-document staff-visible flag. No foreign key to other modules' rows (requirements, participants), as already done in Interview Management.
- Deleting a participant still deletes their attempts (existing rule). The Admin is warned on the confirmation, since staff progress goes with them. (my call)

## Reuse: the `ExamGateway`
The attempt stack (flow, marking, running tests, documents) stays in `interview_management`. It implements `ExamGateway`, defined in `app/module.py` next to `RequirementDirectory`; `staff_learning` receives it in `build` and never imports the other module. Only `pdf_response` was added to `service_kit.web`, since both modules send PDFs.

| The gateway offers | Why |
|---|---|
| Start, answer, submit and review an attempt for a participant id, with unlimited retakes for staff | Staff have no assignment; candidates keep today's rule |
| Running tests, for one requirement and for all | A list of all running tests did not exist |
| A participant's attempts (`AttemptView`) and the review items (`ReviewItem`) | Progress and review are computed in `staff_learning` |
| Documents for requirements and their files (`StudyDocument`) | Study materials |
| `staff_members` | The Admin's staff list |

Interview Management behaves as before; its tests pass unchanged.

## Security
- Staff pages are guarded by a staff permission set; Admin has all. One permission checker serves both roles.
- Candidates cannot sign in to the web app. Staff cannot reach Admin routes.
- Correct answers and passages reach the browser only after the attempt is closed.
- Document downloads check the staff-visible flag on every request.
- Login limits and hashed passwords are the existing ones.

## Left to the builder
Page layout using ui_kit components (new components get their own folder and CSS); exact permission names; migration numbering (next after 0015); trend chart style.

## Not in this design
The courses-taken and learning-completed numbers now come from the [Academy](../academy/design.md), which is built. Staff-to-candidate conversion by import. Email. Certificates.

## Changes made while building
- The participant's session stamp is replaced whenever the kind changes (candidate to staff or back), so a session from before the change is refused.
- The audit log has labels for the new actions: Created domain, Renamed domain, Deleted domain, Changed domain tests and Changed study materials.
- The Admin's page for a person has a Courses card fed by the [Academy](../academy/design.md): "This person has not enrolled in any course yet." when empty.

## Revision 2026-12-07: Domains removed
Decided with you: the Domains section goes completely, and the Academy's categories take its place for courses. Categories stay on courses only; tests, study materials and progress are not given categories. Existing subject domains and their test groupings are deleted. Everything else here is my call and needs your approval.

- **What goes.** The **Domains** menu item and its pages (`/learning/domains`, a subject's details page, create, rename, delete, choose tests); the `staff_domain` and `staff_domain_test` tables; the `DomainService`; the audit actions' creation (the four `domain.*` labels stay registered so old audit lines still read well). The routes answer 404 afterwards. Tests, results and documents are untouched, as the old rule already said. (my call)
- **What stays, under the requirement's own name.** Staff still see their progress, their tests and the study materials grouped by the thing a test is for, which is the requirement; "domain" disappears from the words on every page:
  - Staff dashboard and a person's page: **one card per requirement the person has attempted** (attempts, latest, best, trend), titled with the requirement's title.
  - Tests list: the column that said Domain says **Requirement**.
  - Study materials: **one shelf per requirement** that has documents the Admin made visible, titled with the requirement's title.
  - The Admin menu group keeps **Study materials** and **Staff progress**.
  A requirement that no longer exists shows no card or shelf, as before. (my call)
- **Migration 0026** drops the two tables (their rows go); the downgrade recreates them empty. It touches nothing else. (my call)
- **Academy.** The course domain tag is no longer a planned phase: categories do that job. The Academy design's Domains note says so. (my call)
- **As built (2026-12-07).** The Domains menu item, pages and `DomainService` are gone and migration 0026 drops `staff_domain` and `staff_domain_test`. The staff dashboard and a person's page show one card per requirement attempted, the Tests list column is **Requirement**, and Study materials has one shelf per requirement; no page says "domain". The four `domain.*` audit labels stay registered as history only, so old audit lines still read "Created domain" and so on. `/learning/domains*` answers 404.
- **Pattern reference.** The Domains pages were the reference for the shared page pattern; the Categories pages (`academy_admin_categories.html`, `academy_admin_category.html`) are now the reference, and the Academy design and the standing UI note point to them. (my call)
- **As built (2026-12-07, menu).** The Admin's Study materials and Staff progress items now sit in the **Academy** dropdown after Analytics, Categories and Courses; the separate Staff Learning group heading is gone from the Admin sidebar (both modules use the menu name Academy and the same icon, and Academy comes first in the installed list). The staff menu and the addresses are unchanged. The Admin dashboard section has no heading of its own either (its title is empty and the shared section block leaves the heading out), so the four tiles and the monthly panel follow the Academy section.
