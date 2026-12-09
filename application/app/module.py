"""What a module gives the application. Modules know this contract, not each other."""

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol, TypeVar

from ai_kit.llm.live import GatewayConfig
from litestar import Request
from service_kit.auth.service import Authenticator
from service_kit.permissions import PermissionChecker
from ui_kit import Table, Tile


# Runs one queued job for the saved item with this ID.
JobHandler = Callable[[str], Awaitable[None]]


@dataclass(frozen=True)
class RequirementInfo:
    """A requirement as modules other than its owner see it."""

    id: str
    title: str
    description: str
    must_have: tuple[str, ...]
    nice_to_have: tuple[str, ...]
    pass_score: int


class RequirementDirectory(Protocol):
    async def list(self) -> list[RequirementInfo]:
        """All requirements, newest first."""

    async def find(self, requirement_id: str) -> RequirementInfo | None: ...


class PeopleDirectory(Protocol):
    async def ensure(self, name: str, email: str) -> None:
        """Make sure a person with this name and email is on the People list: nothing changes if the email is already there."""


T = TypeVar("T")


@dataclass(frozen=True)
class LiveValues:
    """The settings that can change while the application runs."""

    revision: int
    gateway: GatewayConfig
    context_size: int
    analysis_concurrency: int
    max_upload_mb: int
    max_pages: int
    interview_max_pages: int
    portal_url: str


class LiveSettings(Protocol):
    def current(self) -> LiveValues:
        """The values in force now; never waits on the database."""

    async def refresh(self) -> None:
        """Pick up a newer snapshot if there is one."""

    def view(self, base: T) -> T:
        """A copy of the settings object whose changeable values are read live."""


@dataclass(frozen=True)
class Panel:
    """A table the module wants shown on the dashboard."""

    title: str
    table: Table
    link_label: str = ""
    link_href: str = ""


@dataclass(frozen=True)
class DashboardSection:
    title: str
    tiles: list[Tile]
    panels: list[Panel] = field(default_factory=list)
    services: list[dict] = field(default_factory=list)  # rows: name, status, detail


@dataclass(frozen=True)
class RunningTest:
    """A test staff may start now."""

    requirement_id: str
    title: str
    question_count: int
    minutes: int
    pass_rating: int


@dataclass(frozen=True)
class AttemptView:
    id: str
    requirement_id: str
    title: str
    number: int
    status: str  # open, submitted or expired
    marks: int | None
    total: int
    rating_tenths: int | None
    passed: bool
    started_at: datetime
    submitted_at: datetime | None
    seconds_left: int


@dataclass(frozen=True)
class QuestionView:
    """A question as the taker sees it: no answer key."""

    id: str
    position: int
    text: str
    options: list[str]
    marks: int
    chosen: int | None


@dataclass(frozen=True)
class ReviewItem:
    """A marked question with where it came from. `document_name` is empty on old attempts."""

    text: str
    options: list[str]
    correct: int
    chosen: int | None
    marks: int
    passage: str
    quote: str
    document_name: str


@dataclass(frozen=True)
class StudyDocument:
    id: str
    name: str
    requirement_ids: tuple[str, ...]


class ExamGateway(Protocol):
    """The exam flow for other modules, always for one participant."""

    def staff_authenticator(self) -> Authenticator:
        """Accepts enabled staff only, checked on every request."""

    async def participant_id(self, session_id: str | None) -> str | None:
        """Who a staff session belongs to."""

    async def running_tests(self) -> list[RunningTest]: ...

    async def assigned(self, participant_id: str) -> set[str]:
        """Requirement IDs."""

    async def start(self, participant_id: str, requirement_id: str) -> AttemptView:
        """The running attempt or a new one; raises `Rejected("not_open")` when the test is not open."""

    async def questions(self, participant_id: str, attempt_id: str) -> list[QuestionView] | None: ...

    async def save_answer(self, participant_id: str, attempt_id: str, question_id: str, option: int) -> bool: ...

    async def submit(self, participant_id: str, attempt_id: str, choices: dict[str, int],
                     violation: str = "") -> AttemptView | None: ...

    async def attempts(self, participant_id: str) -> list[AttemptView]:
        """Finished attempts, newest first."""

    async def attempt(self, participant_id: str, attempt_id: str) -> AttemptView | None: ...

    async def review(self, participant_id: str, attempt_id: str) -> list[ReviewItem] | None:
        """Only for the participant's own attempt once it is no longer open."""

    async def documents(self, requirement_ids: Iterable[str]) -> list[StudyDocument]: ...

    async def document_file(self, document_id: str) -> tuple[str, bytes] | None: ...

    async def staff_members(self) -> list[tuple[str, str]]:
        """Participant ID and name of every enabled staff member."""


@dataclass(frozen=True)
class CourseProgress:
    """One course a staff member took part in. `state` is Enrolled, In progress, Paused, Completed or Left."""

    title: str
    author: str
    state: str
    done: int
    total: int


class LearningReport(Protocol):
    """What the Academy reports about a learner to other modules."""

    async def courses_of(self, participant_id: str) -> list[CourseProgress]:
        """Every enrolment of the learner, left ones included, newest first."""


@dataclass(frozen=True)
class Module:
    name: str
    navigation: tuple[tuple[str, str, str], ...]  # label, address, icon
    audit_actions: dict[str, str]
    handlers: list
    state: dict
    dashboard: Callable[[Request], Awaitable[DashboardSection]]
    templates: object  # folder
    jobs: dict[str, JobHandler] = field(default_factory=dict)  # by kind, unique across modules
    requirements: RequirementDirectory | None = None  # set by the module that owns requirements
    people: PeopleDirectory | None = None  # set by the module that owns people
    live: LiveSettings | None = None  # set by the module that owns the settings
    exams: ExamGateway | None = None  # set by the module that owns the exams
    staff_navigation: tuple[tuple[str, ...], ...] = ()  # label, address, icon, [dropdown]: what staff see; the dropdown defaults to the module's name, "" means none
    staff_menu_icon: str = ""  # when set, the staff items form a dropdown titled with the module's name
    menu_name: str = ""  # the title of the Admin dropdown; the module's name when empty
    menu_icon: str = ""  # when set, the Admin items form a dropdown titled `menu_name or name`


@dataclass(frozen=True)
class PortalPart:
    """What a module gives the test portal: its pages and who may sign in to them."""

    handlers: list
    authenticator: Authenticator
    permissions: PermissionChecker
    state: dict
    templates: object  # folder
