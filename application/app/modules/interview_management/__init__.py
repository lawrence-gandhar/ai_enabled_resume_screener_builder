"""Interview Management: documents, questions and participants. The application uses `build`, the portal `portal`."""

from pathlib import Path

from ai_kit.files import FileStore
from ai_kit.jobs import JobQueue
from ai_kit.llm.base import Embedder, LanguageModel
from ai_kit.vectors import VectorStore
from litestar import Request
from service_kit.app import Resources
from service_kit.audit.service import AuditService
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from ui_kit import Tile

from app.module import DashboardSection, LiveSettings, Module, PeopleDirectory, PortalPart, RequirementDirectory
from app.modules.interview_management.container import build_services
from app.modules.interview_management.exams.attempts import AttemptService
from app.modules.interview_management.exams.marking import passed
from app.modules.interview_management.exams.setup import SetupService
from app.modules.interview_management.gateway import InterviewGateway
from app.modules.interview_management.participants.assignments import AssignmentService
from app.modules.interview_management.participants.authenticator import ParticipantAuthenticator, ParticipantChecker
from app.modules.interview_management.repository import Repository
from app.modules.interview_management.settings import InterviewSettings
from app.modules.interview_management.web.documents import DocumentController
from app.modules.interview_management.web.participants import AssignmentController, ParticipantController
from app.modules.interview_management.web.portal import PAGES as PORTAL_PAGES
from app.modules.interview_management.web.questions import QuestionController
from app.modules.interview_management.web.requirements import InterviewController
from app.modules.interview_management.web.results import ResultController
from app.modules.interview_management.web.setup import TestSetupController


async def _dashboard(request: Request) -> DashboardSection:
    found = request.app.state.interviews
    documents = await found.documents.list()
    counts = await found.questions.approved_counts()
    approved = sum(counts.get(r.id, 0) for r in await found.links.requirements())
    ready = sum(d.status == "ready" for d in documents)
    failed = sum(d.status == "failed" for d in documents)
    taken = [a for a in await found.attempts.everything() if a.status != "open"]
    successes = sum(passed(a) for a in taken)
    return DashboardSection("Interview Management", [
        Tile("Documents", str(len(documents)), "la-file-pdf"),
        Tile("Vectorized", str(ready), "la-check-circle", "success" if ready else "neutral"),
        Tile("Failed documents", str(failed), "la-exclamation-triangle", "danger" if failed else "neutral"),
        Tile("Approved questions", str(approved), "la-question-circle", "success" if approved else "neutral"),
        Tile("Participants", str(len(await found.participants.list())), "la-user-graduate"),
        Tile("Tests taken", str(len(taken)), "la-poll"),
        Tile("Passed", str(successes), "la-trophy", "success" if successes else "neutral"),
    ])


def portal(sessions: async_sessionmaker[AsyncSession], audit: AuditService,
           requirements: RequirementDirectory) -> PortalPart:
    """The portal's share: it needs no model, queue, files or Admin settings."""
    repository = Repository(sessions)
    setups = SetupService(repository, requirements, audit)
    return PortalPart(
        handlers=PORTAL_PAGES,
        authenticator=ParticipantAuthenticator(repository),
        permissions=ParticipantChecker(),
        state={"assignments": AssignmentService(repository, requirements, audit), "setups": setups,
               "attempts": AttemptService(repository, requirements, setups, audit)},
        templates=Path(__file__).parent / "templates",
    )


def build(
    settings: InterviewSettings,
    resources: Resources,
    *,
    requirements: RequirementDirectory,
    queue: JobQueue,
    embedder: Embedder | None = None,
    model: LanguageModel | None = None,
    vectors: VectorStore | None = None,
    live: LiveSettings | None = None,
    people: PeopleDirectory | None = None,
) -> Module:
    services = build_services(settings, resources.sessions, resources.audit, requirements=requirements, queue=queue,
                              embedder=embedder, model=model, vectors=vectors, live=live, people=people)
    return Module(
        name="Interview Management",
        navigation=(("Documents", "/interview/documents", "la-file-pdf"),
                    ("Interviews", "/interview/requirements", "la-clipboard-check"),
                    ("Participants", "/interview/participants", "la-user-graduate"),
                    ("Results", "/interview/results", "la-poll")),
        audit_actions={
            "document.upload": "Uploaded document", "document.vectorize": "Vectorized document",
            "document.delete": "Deleted document", "document.link": "Changed document links",
            "question.generate": "Requested questions", "question.edit": "Changed question",
            "question.approve": "Approved question", "question.reject": "Rejected question",
            "participant.create": "Added participant", "participant.update": "Changed participant",
            "participant.password": "Reset password", "participant.enable": "Enabled participant",
            "participant.disable": "Disabled participant", "participant.delete": "Deleted participant",
            "participant.assign": "Changed participants",
            "test.settings": "Changed test settings", "test.open": "Opened test", "test.close": "Closed test",
            "test.start": "Started test", "test.submit": "Submitted test", "test.retake": "Allowed another attempt",
        },
        handlers=[DocumentController, InterviewController, QuestionController, ParticipantController,
                  AssignmentController, TestSetupController,
                  ResultController],
        state={"interviews": services},
        dashboard=_dashboard,
        templates=Path(__file__).parent / "templates",
        jobs=services.jobs,
        exams=InterviewGateway(services, FileStore(settings.interview_files_path)),
    )
