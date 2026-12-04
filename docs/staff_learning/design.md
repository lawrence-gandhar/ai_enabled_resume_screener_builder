# Staff Learning: design

Dataflow: [system_designs/staff_learning/data_flow.drawio](../../system_designs/staff_learning/data_flow.drawio)

Status: draft for approval. No product code is written until this is approved and a detailed plan is written from it.

## Context

Staff are part of the same organisation as the Admin. They need their own area to take tests, check the questions after a test, download study material, retake as often as they like, and watch their progress per domain. Tests and results already exist in [Interview Management](../interview_management/design.md); this module adds the staff side on top and does not change any stored result.

An Academic module (a learning center with courses for staff) comes later. It is not designed here; this design only keeps a clean place for it to attach.

## Decided by you
- Admin and staff share one app and one sign-in. The role gives each its own menu, permissions and dashboard.
- The Admin turns a person from candidate into staff, and assigns tests to staff.
- Staff can see tests that are running and take any of them, assigned or not.
- Staff retake as many times as they want. Earlier results never change.
- A domain is a subject or a requirement.
- This is a new module, `staff_learning`. Shared code that both it and Interview Management need moves to a new `shared/exam_kit` package.
- Candidates stay on the isolated test portal.
- The Admin monitors each staff member's progress and overall growth, including courses taken and learning completed from the learning portal (courses part waits for the Academic design).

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
both use shared/exam_kit for attempts, marking, running tests, downloads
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
- **Courses and learning completed:** a "Courses" section on each person's page is reserved. It stays empty, saying courses appear once the Academic module exists, because courses and completion are not designed yet. When Academic is designed, it supplies the data through its own contract. (my call)
- Assigning tests and changing participant type reuse the existing Participants pages.

### Marks and rating
Unchanged: marks are the sum for correct answers, rating is marks ÷ total × 10 to one decimal, passed at or above the pass rating.

## Rules for data
- Database text columns are `TEXT` with no length limit.
- A result is never edited. A retake only adds a new attempt. The only change to an old attempt remains closing one that timed out.
- A new migration adds `passage`, `quote`, `document_id` and `document_name` to the stored attempt questions, filled for new attempts only. Older attempts show "source not recorded". (my call)
- New tables: domain, domain membership (test to domain), and a per-document staff-visible flag. No foreign key to other modules' rows (requirements, participants), as already done in Interview Management.
- Deleting a participant still deletes their attempts (existing rule). The Admin is warned on the confirmation, since staff progress goes with them. (my call)

## Reuse: what moves into `shared/exam_kit`
| Moves or is added | Why |
|---|---|
| Attempt flow (start, answer, submit, settle), taking a participant id and a retake policy instead of an assignment | Staff have no assignment and retake freely; candidates keep today's rule |
| Marking (draw, score, passed, rating) | Used by both |
| Running-tests lookup, for one requirement and for all | A list of all running tests does not exist yet |
| Document download response | No download exists for interview documents |

Interview Management switches to exam_kit with no change in behaviour; its tests must pass before and after. `staff_learning` calls Interview Management's data only through exam_kit and the existing requirement directory; modules still do not import each other.

## Security
- Staff pages are guarded by a staff permission set; Admin has all. One permission checker serves both roles.
- Candidates cannot sign in to the web app. Staff cannot reach Admin routes.
- Correct answers and passages reach the browser only after the attempt is closed.
- Document downloads check the staff-visible flag on every request.
- Login limits and hashed passwords are the existing ones.

## Left to the builder
Page layout using ui_kit components (new components get their own folder and CSS); exact permission names; migration numbering (next after 0015); trend chart style.

## Not in this design
The Academic module (courses), and so the courses-taken and learning-completed numbers the Admin wants to see. Staff-to-candidate conversion by import. Email. Certificates.
