# Academy: design

Dataflow: [system_designs/academy/data_flow.drawio](../../system_designs/academy/data_flow.drawio)

Status: approved. Phases 1 to 5 built (menu, resources, courses, the catalog, enrolment, progress and ratings); the other phases follow, each with its own plan.

## Context
[Staff Learning](../staff_learning/design.md) lets staff take tests and watch their growth. The Academy adds a learning management system on top: staff write courses and share resources, other staff enrol, learn at their own pace, and rate what helped. It replaces the earlier idea of an "Academic" module with admin-made courses: here staff are the authors.

## Decided by you
- The staff menu item "Study materials" becomes **Academy**, a dropdown: **My Learning**, **Catalog**, **Created Courses**, **Resources**.
- **My Learning** lists the courses the staff member enrolled in. **Catalog** lists courses created by other staff. **Created Courses** lists the staff member's own courses. **Resources** lists the files the staff member uploaded for others to read; they can be attached to the courses the staff member created.
- Staff can start, pause, resume and unenrol from a course, and watch their progress in it.
- Enrolled staff can rate the course and its resources.
- The author publishes a course (Draft or Published) with no Admin approval. The Admin can unpublish.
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
- A new module `academy` holds the courses, lessons, resources, enrolments and ratings. It does not import other modules. `staff_learning` keeps tests and domains. (my call)
- The sidebar gains a collapsible group, so Academy shows as a dropdown with four items; the group stays open when any item in it is the current page. (my call)
- The existing admin-chosen study materials (documents from Interview Management) stay available and appear in **Resources** as "From the Admin". The old Study materials page is replaced by Academy. (my call)

### Resources
- A resource is a PDF file or an external link, with a title and a short description. Other file types and video come later. (my call)
- The owner can edit and delete it. Deleting a resource that is used in a lesson is refused until it is removed from the lesson. (my call)
- A resource is private to its owner until it is attached to a published course or marked **Shared** in Resources. Downloads check this on every request. (my call)

### Courses
- A course has a title, a description, an optional domain and a status (Draft or Published). Only the author edits it. Draft courses never show in the Catalog.
- Lessons are ordered and can be moved. A lesson is a note (text), a resource (file or link), or both.
- Editing a published course is allowed. Completed lessons stay counted; a new lesson lowers the percentage until done. (my call)
- Unpublishing hides the course from the Catalog. Enrolled staff keep access to it. (my call)
- Deleting a course that has enrolments is refused; the author unpublishes it instead. (my call)

### Learning
- **Catalog:** published courses by other staff, with the author, lesson count, average rating and number of learners. Enrol starts in the state "Enrolled".
- States: Enrolled, In progress, Paused, Completed. **Start** moves Enrolled to In progress; opening a lesson marks it in progress; **Pause** and **Resume** switch between In progress and Paused; the last lesson done sets Completed. (my call)
- **Unenrol** removes the course from My Learning. Progress and rating are kept, so enrolling again restores them. (my call)
- Staff mark each lesson done themselves. Pausing keeps progress; there is no clock. (my call)
- **My Learning** shows each enrolled course with its state and a progress bar; the course page shows lesson by lesson progress.

### Ratings
- An enrolled staff member (or one who unenrolled after enrolling) can rate a course and each resource used in it from 1 to 5 with an optional comment, and change their own rating later. Authors see the average and the comments, with the rater's name. (my call)
- Staff cannot rate their own course or resource.

### Admin
- Menu group **Academy** (Admin): all courses with author, status, learners and average rating; the Admin can unpublish or republish. (my call)
- The Admin's page for a person shows the courses that person enrolled in, their state and progress. This fills the Courses placeholder from Staff Learning, through a contract, not an import. (my call)
- The Admin dashboard gains courses, learners and completions. (my call)
- Admin does not create courses; staff do. (my call)

### Domains
A course may be tagged with one Staff Learning domain by its ID. This is a plain stored ID with no link between modules, so later reporting can join learning with test growth. The tag is deferred to the Admin reporting phase: choosing a domain needs a new cross-module contract and nothing reads it before then, so phase 3 courses carry no domain.

## Rules for data
- Database text columns are `TEXT` with no length limit. IDs come from `new_id`. No foreign key to other modules' rows (participants, domains, documents); staff are referred to by participant ID.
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
3. **Courses:** create, lessons, attach resources, publish; Created Courses and Catalog.
4. **Enrolment and progress:** enrol, start, pause, resume, unenrol, mark lessons done, My Learning.
5. **Ratings:** course and resource ratings with comments.
6. **Admin:** course list and unpublish, learner progress on the person page, dashboard numbers.
Later: quizzes (reusing the test engine), certificates, video, other file types.

Each phase gets its own plan and works on its own.

## Left to the builder
Page layout with ui_kit components (new components, such as the dropdown group and a rating control, get their own folder and CSS); permission names; migration numbering (next after 0017); table names.

## Not in this design
Quizzes, certificates, video and non-PDF uploads, Admin-authored courses, approval before publishing, email notices.
