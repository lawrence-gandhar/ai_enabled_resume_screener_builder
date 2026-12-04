# Academy phase 1: menu and module shell

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Staff see an **Academy** dropdown (My Learning, Catalog, Created Courses, Resources) in place of "Study materials"; each page exists and is empty. No data or tables yet.

**Architecture:** The sidebar component learns a collapsible group (a native `<details>`, no JavaScript). A module may declare that its staff menu items form a dropdown; the product passes that to `app_page`, which marks the items. A new `academy` module owns four empty staff pages behind a new `use_academy` permission, and is registered like the others.

**Tech Stack:** Litestar, Jinja templates, ui_kit components (per-component CSS), pytest.

**Spec:** [docs/academy/design.md](../design.md), sections "Module and menu" and "Phases" (phase 1).

## Global Constraints
- Modules never import each other; the Academy module imports only `app.module`, `service_kit`, `ui_kit`, `ai_kit`.
- Reusable UI goes in ui_kit; each component has its own folder with `.html` and `.css`; no new component is needed here (the sidebar is extended).
- Permission names are plain strings in `app/auth.py` `STAFF_ALLOWED`, the same strings as the module's own `Permission`.
- README.md is updated in the same commit as the behaviour.
- TEXT columns, `new_id` IDs: not used in this phase (no tables).
- Linear history, no merge of main into the branch; Sonnet-only subagents.
- Tests run per the README "Test" section; the suite is ui_kit 90, ai_kit 114 (2 skipped), application 855 (12 skipped) before this phase. Existing tests may only change where this plan says so.

## Review Focus
- A dropdown whose active page is first, middle or last still opens, and flat items before and after it are unchanged.
- Two dropdown groups next to each other each get their own `<details>`.
- The Admin dashboard shows no empty "Academy" block.
- `/staff/materials` still works and highlights Resources, with the dropdown open.
- Every Academy address needs sign-in (303 to login when signed out).
- Item labels and group titles are escaped.

## Rulings (so the builder does not guess)
- The old Study materials page and its download route stay at `/staff/materials` until phase 2 folds them into Resources; the Resources page links to it. Only its menu entry is removed.
- The Admin menu is unchanged in phase 1 (`navigation=()` for Academy).

---

### Task 1: Sidebar dropdown group

**Files:**
- Modify: `shared/ui_kit/ui_kit/models.py` (`NavItem`), `shared/ui_kit/ui_kit/components/sidebar/sidebar.html`, `shared/ui_kit/ui_kit/components/sidebar/sidebar.css`
- Test: `shared/ui_kit/tests/test_components.py`

**Interfaces:**
- Produces: `NavItem(label, href, icon, active=False, group="", menu_icon="")`. When `menu_icon` is non-empty the item belongs to a dropdown titled `group`, shown with that icon. Items of one dropdown are consecutive and share `group`.

- [ ] **Step 1: Write the failing tests** in `test_components.py`, using the file's `render`/`use` helpers:
  - `test_sidebar_dropdown_wraps_its_items_in_one_details`: items `Home` (flat), `A`, `B` with `group="Academy", menu_icon="la-graduation-cap"`, then flat `Z`. Assert exactly one `<details`, the title `Academy` appears once inside a `<summary`, both child links are inside the details, `Home` and `Z` are outside it, and the flat group heading class `ui-sidebar__group` does not appear for Academy.
  - `test_sidebar_dropdown_is_open_only_when_a_child_is_active`: with `B` active, `<details` carries ` open`; with none active, it does not. Repeat with the active child first, middle and last (parametrize).
  - `test_sidebar_two_adjacent_dropdowns_get_separate_details`: groups `One` and `Two`, both with `menu_icon`; assert `count("<details") == 2`.
  - `test_sidebar_escapes_dropdown_text`: group `<b>x</b>` renders as `&lt;b&gt;`.
  - The existing `test_sidebar_shows_each_group_heading_once` must keep passing unchanged.
- [ ] **Step 2: Run** `cd shared/ui_kit && python -m pytest tests/test_components.py -q`. Expected: the new tests FAIL (unknown argument `menu_icon` / no `<details`).
- [ ] **Step 3: Add `menu_icon: str = ""` to `NavItem`** in `models.py`, with a comment saying what it marks.
- [ ] **Step 4: Extend `sidebar.html`.** For an item with `menu_icon`: when it is the first of its group (first overall, or the previous item has a different group or no `menu_icon`), open `<details class="ui-sidebar__menu"{% if open %} open{% endif %}>` with a `<summary class="ui-sidebar__link">` holding the icon, the group title and a chevron icon (`la-angle-down`), then `<div class="ui-sidebar__sub">`; render the link as the existing link markup plus class `ui-sidebar__link--sub`; when it is the last of its group (last overall or next item differs in group), close `</div></details>`. `open` is true when any item of that group is active (`items|selectattr("group", "equalto", item.group)|selectattr("active")|list`). Items without `menu_icon` keep today's markup, including the group heading rule.
- [ ] **Step 5: Style it in `sidebar.css`** (only this file): summary reuses the link look, hides the default marker (`list-style: none`, `::-webkit-details-marker`), chevron on the right turning when `[open]`; sub links indented about `1.6rem`; the rule uses `.ui-layout` prefix like the existing link rules so it wins over layout styles.
- [ ] **Step 6: Run** the ui_kit suite: `cd shared/ui_kit && python -m pytest -q`. Expected: all pass (90 plus the new ones).
- [ ] **Step 7: Commit is not made per task** (the owner wants one commit for the phase); leave the changes in the working tree.

### Task 2: Let a module declare a staff dropdown

**Files:**
- Modify: `application/app/module.py` (`Module`), `shared/service_kit/service_kit/app.py` (`Product`), `application/app/product.py`, `shared/service_kit/service_kit/web.py` (`app_page`), `application/app/templates/dashboard.html`
- Test: `application/tests/test_web_app.py` (or the existing product/menu test module; add one file `application/tests/test_staff_menu.py` if none fits)

**Interfaces:**
- Consumes: `NavItem.menu_icon` from Task 1.
- Produces: `Module.staff_menu_icon: str = ""` (non-empty: this module's staff items form a dropdown titled `module.name`); `Product.staff_menus: dict[str, str]` (default empty; group title to icon); `app_page` passes `menu_icon=product.staff_menus.get(group, "")` for staff sessions only. `Product.staff_navigation` tuples stay `(label, href, icon, group)`, so `tests/test_staff_auth.py` is unchanged.

- [ ] **Step 1: Write the failing tests:**
  - `test_product_collects_staff_menus`: build `product([...])` from two `Module` stubs (one with `staff_menu_icon="la-x"`); assert `staff_menus == {"Academy": "la-x"}` and the other module is absent.
  - `test_staff_page_marks_dropdown_items`: through a small app or the existing staff web fixture, a staff page response contains `<details` once the Academy module exists (this check may live in Task 3; here test `app_page`'s item building directly if it can be called with a fake request, otherwise leave it to Task 3 and say so in the report).
  - `test_admin_dashboard_skips_sections_without_tiles_or_panels`: render `dashboard.html`-equivalent through the Admin dashboard with the Academy module installed (Task 3), or, here, assert the template contains the guard by rendering with one empty `DashboardSection("Empty", [])` and checking the title `Empty` is absent.
- [ ] **Step 2: Run** the new tests; expected FAIL.
- [ ] **Step 3: Implement.** `Module.staff_menu_icon: str = ""`; `Product.staff_menus: dict[str, str] = field(default_factory=dict)`; `product()` fills `staff_menus` from modules with a non-empty icon; `app_page` builds `NavItem(label, href, icon, href == active, group, menus.get(group, ""))` for staff and leaves the Admin branch as is; `dashboard.html` wraps each section in `{% if section.tiles or section.panels %}`.
- [ ] **Step 4: Run** `cd application && python -m pytest -q`. Expected: no regressions (855 passed, 12 skipped, plus new tests).

### Task 3: The `academy` module, its pages, the menu swap, README

**Files:**
- Create: `application/app/modules/academy/__init__.py` (`build(settings, resources) -> Module`), `permissions.py`, `web/__init__.py`, `web/staff.py`, `templates/academy_page.html`
- Modify: `application/app/modules/__init__.py`, `application/app/installed.py` (append after staff_learning), `application/app/auth.py` (`STAFF_ALLOWED` adds `"use_academy"`), `application/app/modules/staff_learning/__init__.py` (remove the "Study materials" staff entry), `application/app/modules/staff_learning/web/staff.py` (materials page passes `active="/academy/resources"`), `README.md`, `docs/academy/design.md` (status line), `docs/architecture.md` (module list, if it lists modules)
- Test: `application/tests/academy/__init__.py`, `application/tests/academy/test_menu.py`; update `application/tests/staff_learning/test_staff_web.py` lines near 105-115 and `test_admin_web.py` near 146-149 only as described below

**Interfaces:**
- Consumes: `Module.staff_menu_icon` (Task 2); `require` from `service_kit.auth.guards`; `app_page` from `service_kit.web`; ui_kit macros `page_header`, `card`, `empty_state`.
- Produces: `Permission.USE_ACADEMY = "use_academy"` (a `StrEnum` in `academy/permissions.py`); routes `GET /academy` (My Learning), `/academy/catalog`, `/academy/created`, `/academy/resources`, each guarded with `require(Permission.USE_ACADEMY, "academy")` and each calling `app_page(request, "academy_page.html", <its own address>, title=..., subtitle=..., empty=..., icon=...)`. Module values: `name="Academy"`, `navigation=()`, `staff_menu_icon="la-graduation-cap"`, `staff_navigation=(("My Learning","/academy","la-book-reader"),("Catalog","/academy/catalog","la-th-list"),("Created Courses","/academy/created","la-chalkboard-teacher"),("Resources","/academy/resources","la-folder-open"))`, `audit_actions={}`, `state={}`, a `dashboard` that returns `DashboardSection("Academy", [])`.

Page text (exact): My Learning, "Courses you have enrolled in." empty "You have not enrolled in any course yet."; Catalog, "Courses created by other staff." empty "No courses are published yet."; Created Courses, "Courses you have created." empty "You have not created any course yet."; Resources, "Files and links you share for others to read." empty "You have not added any resource yet." The Resources page also shows a card "From the Admin" with a link "Study materials" to `/staff/materials`.

- [ ] **Step 1: Write the failing tests** in `tests/academy/test_menu.py`, using the staff fixtures imported as `test_staff_web.py` does (`admin, get, sign_in, staff, web` from `tests.test_staff_auth`):
  - `test_staff_menu_shows_the_academy_dropdown`: sign in as staff, `GET /staff`; the page has one `<details`, the title `Academy`, and links to the four addresses; it has no `href="/staff/materials"` and no label "Study materials" in the sidebar; Dashboard, Tests, My results are still there.
  - parametrized `test_each_academy_page_renders_its_empty_state_and_opens_the_menu` over the four addresses: status 200, the exact empty text, `aria-current="page"` on its own link, and `<details` has ` open`.
  - `test_resources_links_to_the_admin_study_materials`: Resources contains `href="/staff/materials"`; `GET /staff/materials` still returns 200, and its page has the dropdown open with Resources current.
  - `test_academy_needs_a_sign_in`: signed out, each address returns 303 with `location` starting `/login`.
  - `test_the_admin_menu_and_dashboard_have_no_academy`: sign in as the env admin; `GET /` has no `href="/academy` and no `Academy` heading.
  - Update `test_a_staff_menu_replaces_...` (staff_learning): the entry list becomes `("/staff", "/staff/tests", "/staff/results")` and labels `("Dashboard", "Tests", "My results")`; `test_every_staff_route_needs_a_staff_sign_in` keeps `/staff/materials` (still a route). `test_admin_web.py` is unchanged (Admin "Study materials" stays).
- [ ] **Step 2: Run** `cd application && python -m pytest tests/academy tests/staff_learning -q`. Expected: FAIL (no `/academy`).
- [ ] **Step 3: Implement the module** as in Interfaces, with one controller of four `@get` handlers sharing a small helper that builds the context (no repetition), and `academy_page.html` using the shared macros (page header, one card with `empty_state`; the Resources handler passes `extra_link` for the Admin card). Copy `staff_learning`'s `build(...)` shape. Register in `modules/__init__.py` and `installed.py`; add `"use_academy"` to `STAFF_ALLOWED` with the comment kept accurate.
- [ ] **Step 4: Menu swap.** Remove the `("Study materials", "/staff/materials", "la-book")` entry from `staff_learning` `staff_navigation`; change the materials handler's `active` to `"/academy/resources"`.
- [ ] **Step 5: Run the full suites** (ui_kit, ai_kit, application per README "Test"). Expected: all pass; application is 855 plus the new tests, 12 skipped.
- [ ] **Step 6: README and docs.** In README's Staff Learning section replace the "Study materials" staff item with the Academy dropdown and say the pages are empty until later phases; add Academy to the Layout row for modules and keep the design link; set the design status line to "Phase 1 built: menu and empty pages; the rest is designed." If `docs/architecture.md` lists modules, add the Academy.
- [ ] **Step 7: Single commit for the whole phase** (owner's rule), on the working branch, staged by path: `feat: add the Academy menu and module shell`, with the attribution line the session gives. Report the commit and test counts.
