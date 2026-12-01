"""The test portal's pages. A participant reaches their own assignments and nothing else."""

from litestar import Request, get
from litestar.response import Template
from service_kit.auth.guards import LoginRequired, require
from service_kit.web import page
from ui_kit import Action, Actions, Column, Table

from app.modules.interview_management.models import Participant
from app.modules.interview_management.permissions import Permission

TAKE_TESTS = require(Permission.TAKE_TESTS, "tests")


async def _participant(request: Request) -> Participant:
    found = await request.app.state.authenticator.account(request.session.get("user"))
    if found is None:  # disabled or reset since the guard looked
        raise LoginRequired
    return found


def _page(request: Request, participant: Participant, template: str, title: str, status_code: int = 200,
          **context) -> Template:
    return page(request, template, status_code, title=title, actor_name=participant.username, **context)


@get("/", guards=[TAKE_TESTS])
async def my_tests(request: Request) -> Template:
    participant = await _participant(request)
    assigned = await request.app.state.assignments.for_participant(participant.id)
    rows = [{"title": requirement.title,
             "actions": Actions([Action("Open", "la-arrow-right", href=f"/tests/{assignment.id}")])}
            for assignment, requirement in assigned]
    table = Table("tests-table", [Column("title", "Test"), Column("actions", "")], rows,
                  "No tests are assigned to you yet.")
    return _page(request, participant, "interview_portal_tests.html", "My tests", table_data=table)


@get("/tests/{assignment_id:str}", guards=[TAKE_TESTS])
async def one_test(request: Request, assignment_id: str) -> Template:
    participant = await _participant(request)
    requirement = await request.app.state.assignments.open(participant.id, assignment_id)
    if requirement is None:
        return _page(request, participant, "interview_portal_missing.html", "Test not found", 404)
    return _page(request, participant, "interview_portal_test.html", requirement.title)


PAGES = [my_tests, one_test]
