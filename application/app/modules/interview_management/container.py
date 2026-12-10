"""Wires the module's services. Web and worker both build them here."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from ai_kit.files import FileStore
from ai_kit.jobs import JobQueue
from ai_kit.llm.base import Embedder, LanguageModel
from ai_kit.llm.gateway import GatewayClient, gateway_client
from ai_kit.llm.live import LiveGatewayClient
from ai_kit.vectors import SqlVectorStore, VectorStore
from service_kit.audit.service import AuditService
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.module import LiveSettings, PeopleDirectory, RequirementDirectory
from app.modules.interview_management.documents.links import LinkService
from app.modules.interview_management.documents.service import DocumentService
from app.modules.interview_management.documents.vectorize import VectorizeJob
from app.modules.interview_management.exams.attempts import AttemptService
from app.modules.interview_management.exams.setup import SetupService
from app.modules.interview_management.models import DocumentChunk
from app.modules.interview_management.participants.assignments import AssignmentService
from app.modules.interview_management.participants.service import ParticipantService
from app.modules.interview_management.questions.generate import GenerationJob
from app.modules.interview_management.questions.service import QuestionService
from app.modules.interview_management.questions.sources import Sources
from app.modules.interview_management.questions.writer import Writer
from app.modules.interview_management.repository import Repository
from app.modules.interview_management.settings import InterviewSettings


@dataclass
class Services:
    documents: DocumentService
    vectorize: VectorizeJob
    links: LinkService
    questions: QuestionService
    generate: GenerationJob
    participants: ParticipantService
    assignments: AssignmentService
    setups: SetupService
    attempts: AttemptService
    repository: Repository
    audit: AuditService

    @property
    def jobs(self) -> dict[str, Callable[[str], Awaitable[None]]]:
        return {"vectorize": self.vectorize.run, "questions": self.generate.run}

    async def run_job(self, kind: str, item_id: str) -> None:
        await self.jobs[kind](item_id)


def model_client(settings: InterviewSettings, live: LiveSettings | None) -> GatewayClient | LiveGatewayClient:
    """The real gateway client: it follows the live settings when there are any, else the .env values."""
    return LiveGatewayClient(lambda: live.current().gateway) if live else gateway_client(settings)


def build_services(
    settings: InterviewSettings,
    sessions: async_sessionmaker[AsyncSession],
    audit: AuditService,
    *,
    requirements: RequirementDirectory,
    queue: JobQueue,
    embedder: Embedder | None = None,
    model: LanguageModel | None = None,
    vectors: VectorStore | None = None,
    live: LiveSettings | None = None,
    people: PeopleDirectory | None = None,
) -> Services:
    settings = live.view(settings) if live else settings  # limits, pages and the portal link read live
    client = model_client(settings, live)
    embedder, model = embedder or client, model or client
    vectors = vectors or SqlVectorStore(sessions, DocumentChunk, "document_id")
    repository, files = Repository(sessions), FileStore(settings.interview_files_path)
    sources = Sources(repository, embedder)
    setups = SetupService(repository, requirements, audit)
    return Services(
        documents=DocumentService(repository, files, queue, audit, settings, vectors, embedder),
        vectorize=VectorizeJob(repository, files, embedder, vectors, settings),
        links=LinkService(repository, requirements, audit),
        questions=QuestionService(repository, requirements, audit, queue, sources),
        generate=GenerationJob(repository, requirements, sources, vectors, embedder, Writer(model)),
        participants=ParticipantService(repository, audit, settings.admin_username, people),
        assignments=AssignmentService(repository, requirements, audit, settings),
        setups=setups,
        attempts=AttemptService(repository, requirements, setups, audit),
        repository=repository,
        audit=audit,
    )
