"""The word "domain" appears on no Staff Learning or Academy page; the Domains addresses do not exist."""

import re

from service_kit.audit.models import AuditEvent
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from tests.interview_management.conftest import world  # noqa: F401  (fixture)
from tests.interview_management.test_portal import SECRET
from tests.staff_learning.test_admin_web import as_admin
from tests.staff_learning.test_staff_web import begin, document, finish, post, prepare
from tests.test_staff_auth import ADMIN_PASSWORD, admin, get, sign_in, staff, web  # noqa: F401  (fixtures and helpers)

AREAS = ("/learning", "/staff", "/academy")


def _pages(web):  # noqa: F811
    """Every parameter-free page address of the three areas, as the application registered them."""
    found = set()
    for route in web.app.routes:
        if "GET" not in getattr(route, "methods", ()) or "{" in route.path or not route.path.startswith(AREAS):
            continue
        found.add(route.path)
    return sorted(found)


def _scan(web, pages):  # noqa: F811
    for path in pages:
        reply = get(web, path)
        assert reply.status_code in (200, 303, 403, 404), path
        assert not re.search("domain", reply.text, re.I), path


def test_no_rendered_page_says_domain(admin, web, world):  # noqa: F811
    staff(admin)
    rid = prepare(admin)
    document(admin, world, rid, "shown.pdf")
    pages = _pages(web)
    assert "/learning/materials" in pages and "/learning/staff" in pages and "/staff/materials" in pages
    assert any(p.startswith("/academy") for p in pages)
    as_admin(web)
    _scan(web, pages)
    post(web, "/logout")
    assert sign_in(web, "sam", SECRET).status_code == 303
    _scan(web, pages)


def test_the_domain_addresses_are_not_registered(admin, web):  # noqa: F811
    assert not [p for p in _pages(web) if "domain" in p]
    staff(admin)
    sign_in(web, "sam", SECRET)
    for path in ("/learning/domains", "/learning/domains/x"):
        assert get(web, path).status_code in (403, 404)


def test_pages_with_attempts_say_requirement_not_domain(admin, web):  # noqa: F811
    person = staff(admin)
    rid = prepare(admin, "Python developer")
    sign_in(web, "sam", SECRET)
    finish(web, begin(web, rid))
    dashboard = web.get("/staff").text
    assert dashboard.count('class="ui-progress-card"') == 1 and "Python developer" in dashboard
    assert not re.search("domain", dashboard, re.I)
    post(web, "/logout")
    assert sign_in(web, "admin", ADMIN_PASSWORD).status_code == 303
    person_page = web.get(f"/learning/staff/{person.id}").text
    assert person_page.count('class="ui-progress-card"') == 1 and "Python developer" in person_page
    assert not re.search("domain", person_page, re.I)


def test_an_old_domain_audit_row_still_reads_with_its_label(admin, web):  # noqa: F811
    with Session(create_engine(web.db_url)) as session:
        session.add(AuditEvent(actor="admin", action="domain.create", target="Backend", outcome="success", request_id="r"))
        session.commit()
    assert sign_in(web, "admin", ADMIN_PASSWORD).status_code == 303
    page = web.get("/audit")
    assert page.status_code == 200 and "Created domain" in page.text
