"""The test portal's pages. A participant reaches their own assignments and attempts, nothing else."""

from ai_kit.errors import Rejected
from litestar import Request, Response, get, post
from litestar.response import Redirect, Template
from service_kit.auth.guards import LoginRequired, require
from service_kit.web import FormData, page
from ui_kit import Countdown

from app.module import RequirementInfo
from app.modules.interview_management.models import Attempt, Participant
from app.modules.interview_management.permissions import Permission
from app.modules.interview_management.presenters import portal as presenter

TAKE_TESTS = require(Permission.TAKE_TESTS, "tests")


async def _participant(request: Request) -> Participant:
    found = await request.app.state.authenticator.account(request.session.get("user"))
    if found is None:  # disabled or reset since the guard looked
        raise LoginRequired
    return found


async def _assigned(request: Request, assignment_id: str) -> tuple[Participant, RequirementInfo | None]:
    """The participant and the requirement their link opens, if it is theirs."""
    participant = await _participant(request)
    return participant, await request.app.state.assignments.open(participant.id, assignment_id)


def _page(request: Request, participant: Participant, template: str, title: str, status_code: int = 200,
          **context) -> Template:
    return page(request, template, status_code, title=title, actor_name=participant.username, **context)


def _missing(request: Request, participant: Participant) -> Template:
    return _page(request, participant, "interview_portal_missing.html", "Test not found", 404)


def _back(assignment_id: str) -> Redirect:
    return Redirect(f"/tests/{assignment_id}", status_code=303)


async def _standing(request: Request, participant_id: str, requirement_id: str):
    """The latest attempt, and the settings if a new attempt may begin now."""
    attempt = await request.app.state.attempts.latest(participant_id, requirement_id)
    if attempt and (attempt.status == "open" or not attempt.retake_allowed):
        return attempt, None
    return attempt, await request.app.state.setups.available(requirement_id)


@get("/", guards=[TAKE_TESTS])
async def my_tests(request: Request) -> Template:
    participant = await _participant(request)
    rows = []
    for assignment, requirement in await request.app.state.assignments.for_participant(participant.id):
        attempt, setup = await _standing(request, participant.id, requirement.id)
        rows.append((assignment, requirement, presenter.state(attempt, setup is not None)))
    return _page(request, participant, "interview_portal_tests.html", "My tests",
                 table_data=presenter.tests_table(rows))


@get("/tests/{assignment_id:str}", guards=[TAKE_TESTS])
async def one_test(request: Request, assignment_id: str) -> Template:
    participant, requirement = await _assigned(request, assignment_id)
    if requirement is None:
        return _missing(request, participant)
    attempt, setup = await _standing(request, participant.id, requirement.id)
    base = f"/tests/{assignment_id}"
    if attempt and attempt.status == "open":
        return _quiz(request, participant, requirement, attempt, base,
                     await request.app.state.attempts.questions(attempt.id))
    if attempt:
        return _page(request, participant, "interview_portal_result.html", requirement.title,
                     tiles=presenter.result_tiles(attempt), timed_out=attempt.status == "expired",
                     start=f"{base}/start" if setup else "")
    if setup:
        return _page(request, participant, "interview_portal_start.html", requirement.title, start=f"{base}/start",
                     questions=presenter.plural(setup.question_count, "question"),
                     minutes=presenter.plural(setup.minutes, "minute"))
    return _page(request, participant, "interview_portal_test.html", requirement.title)


def _quiz(request: Request, participant: Participant, requirement: RequirementInfo, attempt: Attempt, base: str,
          rows: list) -> Template:
    return _page(request, participant, "interview_portal_quiz.html", requirement.title, attempt_id=attempt.id,
                 submit=f"{base}/submit", questions=presenter.questions(rows, f"{base}/answers"),
                 timer=Countdown(request.app.state.attempts.seconds_left(attempt), "quiz", f"{base}/time"))


@get("/tests/{assignment_id:str}/time", guards=[TAKE_TESTS])
async def time_left(request: Request, assignment_id: str) -> Response:
    """The countdown's source of truth; 0 when nothing is running."""
    participant, requirement = await _assigned(request, assignment_id)
    if requirement is None:
        return Response(None, status_code=404)
    attempts = request.app.state.attempts
    attempt = await attempts.latest(participant.id, requirement.id)
    return Response({"seconds": attempts.seconds_left(attempt) if attempt else 0})


@post("/tests/{assignment_id:str}/start", guards=[TAKE_TESTS])
async def start(request: Request, assignment_id: str) -> Redirect | Template:
    participant, requirement = await _assigned(request, assignment_id)
    if requirement is None:
        return _missing(request, participant)
    try:
        await request.app.state.attempts.start(participant, requirement.id)
    except Rejected:
        pass  # the page says where the test stands
    return _back(assignment_id)


@post("/tests/{assignment_id:str}/answers", guards=[TAKE_TESTS], status_code=200)  # replies 204, 404 or 409
async def save_answer(request: Request, assignment_id: str, data: FormData) -> Response:
    participant, requirement = await _assigned(request, assignment_id)
    if requirement is None:
        return Response(None, status_code=404)
    attempts = request.app.state.attempts
    attempt = await attempts.latest(participant.id, requirement.id)
    option = str(data.get("option", ""))
    saved = bool(attempt and option in {"0", "1", "2", "3"} and await attempts.answer(
        participant.id, attempt.id, str(data.get("question", "")), int(option)))
    return Response(None, status_code=204 if saved else 409)


@post("/tests/{assignment_id:str}/submit", guards=[TAKE_TESTS])
async def submit(request: Request, assignment_id: str, data: FormData) -> Redirect | Template:
    participant, requirement = await _assigned(request, assignment_id)
    if requirement is None:
        return _missing(request, participant)
    attempts = request.app.state.attempts
    attempt = await attempts.latest(participant.id, requirement.id)
    # A page left from an earlier attempt changes nothing.
    if attempt and attempt.id == data.get("attempt"):
        choices = {name[2:]: int(value) for name, value in data.items()
                   if name.startswith("q_") and value in {"0", "1", "2", "3"}}
        await attempts.submit(participant.id, attempt.id, choices, violation=str(data.get("violation", "")))
    return _back(assignment_id)


PAGES = [my_tests, one_test, time_left, start, save_answer, submit]
