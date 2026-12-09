"""Wires the module's services. Web and worker both build them here."""

from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass

from ai_kit.files import FileStore
from ai_kit.graph.checkpoint import open_checkpointer
from ai_kit.graph.pipeline import pipeline
from ai_kit.graph.runner import BatchRunner
from ai_kit.jobs import JobQueue
from ai_kit.llm.base import Embedder, LanguageModel
from ai_kit.llm.gateway import GatewayClient, gateway_client
from ai_kit.llm.live import LiveGatewayClient
from ai_kit.vectors import SqlVectorStore, VectorStore
from service_kit.audit.service import AuditService
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.module import LiveSettings
from app.modules.resume_builder.batches.graph import build_graph, initial
from app.modules.resume_builder.batches.repository import BatchRepository
from app.modules.resume_builder.batches.service import RETRY, START, BatchService
from app.modules.resume_builder.batches.steps import STEP_NAMES, FailureRecorder, cv_steps
from app.modules.resume_builder.cv.render import PdfRenderer
from app.modules.resume_builder.cv.service import CVService
from app.modules.resume_builder.matching.judge import Judge
from app.modules.resume_builder.matching.rate_job import RateJob
from app.modules.resume_builder.matching.ratings import RatingService
from app.modules.resume_builder.matching.repository import RatingRepository
from app.modules.resume_builder.matching.service import MatchService
from app.modules.resume_builder.models import ResumeChunk
from app.modules.resume_builder.people.extractor import Extractor
from app.modules.resume_builder.people.iems import IemsClient
from app.modules.resume_builder.people.profile import ProfileBuilder
from app.modules.resume_builder.people.repository import PeopleRepository
from app.modules.resume_builder.people.resolver import PersonResolver
from app.modules.resume_builder.people.service import PeopleService
from app.modules.resume_builder.repository import Repository
from app.modules.resume_builder.requirements.service import RequirementService
from app.modules.resume_builder.resumes.ingest import IngestJob
from app.modules.resume_builder.resumes.service import ResumeService
from app.modules.resume_builder.settings import ResumeBuilderSettings as Settings


@dataclass
class Services:
    resumes: ResumeService
    requirements: RequirementService
    matches: MatchService
    cvs: CVService
    ingest: IngestJob
    audit: AuditService
    repository: Repository
    profiles: ProfileBuilder
    people: PeopleService
    rating_store: RatingRepository
    ratings: RatingService
    rate: RateJob
    batches: BatchService

    @property
    def jobs(self) -> dict[str, Callable[[str], Awaitable[None]]]:
        return {"ingest": self.ingest.run, "rate": self.rate.run, "cv": self.cvs.run,
                START: self.batches.run, RETRY: self.batches.run_retry}

    async def run_job(self, kind: str, item_id: str) -> None:
        await self.jobs[kind](item_id)


def model_client(settings: Settings, live: LiveSettings | None) -> GatewayClient | LiveGatewayClient:
    """The real gateway client: it follows the live settings when there are any, else the .env values."""
    return LiveGatewayClient(lambda: live.current().gateway) if live else gateway_client(settings)


def build_services(
    settings: Settings,
    sessions: async_sessionmaker[AsyncSession],
    audit: AuditService,
    *,
    queue: JobQueue,
    embedder: Embedder | None = None,
    model: LanguageModel | None = None,
    vectors: VectorStore | None = None,
    live: LiveSettings | None = None,
    saver: Callable[[], AbstractAsyncContextManager] | None = None,
) -> Services:
    settings = live.view(settings) if live else settings  # limits and prompt sizes read live
    client = model_client(settings, live)
    embedder, model = embedder or client, model or client
    vectors = vectors or SqlVectorStore(sessions, ResumeChunk, "resume_id")
    repository, files = Repository(sessions), FileStore(settings.files_path)
    people = PeopleRepository(sessions)
    store, judge = RatingRepository(sessions), Judge(model)
    ratings = RatingService(repository, store, people, queue, audit)
    profiles = ProfileBuilder(people, ratings.refresh_person)
    resumes = ResumeService(repository, files, queue, audit, settings, vectors, profiles)
    requirements = RequirementService(repository, audit, ratings.refresh_requirement)
    ingest = IngestJob(repository, files, embedder, Extractor(model, lambda: settings.text_limit), vectors, settings,
                       PersonResolver(people), profiles)
    batch_repository = BatchRepository(sessions)

    async def is_paused(batch_id: str) -> bool:
        batch = await batch_repository.get(batch_id)
        return bool(batch and batch.paused)

    rate = RateJob(repository, store, ratings, judge, lambda: settings.text_limit, is_paused, batch_repository.detail)

    async def on_outcome(state: dict, outcome: dict) -> None:
        await batch_repository.finish_item(state["batch_id"], state["resume_id"], outcome["status"], outcome["code"])
        await batch_repository.bump(state["batch_id"], outcome["status"])

    worker = pipeline(cv_steps(ingest, rate), item_key="resume_id", is_paused=is_paused,
                      on_failure=FailureRecorder(repository, rate), on_outcome=on_outcome, names=STEP_NAMES,
                      on_activity=lambda state, step, event, attempt: batch_repository.activity(
                          state["batch_id"], state["resume_id"], step, event, attempt))
    runner = BatchRunner(
        batch_repository, lambda checkpointer: build_graph(worker, checkpointer), initial,
        lambda: settings.analysis_concurrency,
        saver or (lambda: open_checkpointer(settings.database_url.get_secret_value())))
    return Services(
        people=PeopleService(people, resumes, audit,
                             IemsClient(settings.iems_base_url, settings.iems_api_key.get_secret_value()),
                             ratings.refresh_person, FileStore(settings.files_path / "photos", suffix="")),
        resumes=resumes,
        requirements=requirements,
        matches=MatchService(repository, store, ratings, requirements),
        cvs=CVService(repository, resumes, requirements, model, PdfRenderer(), queue, audit, settings),
        ingest=ingest,
        audit=audit,
        repository=repository,
        profiles=profiles,
        rating_store=store,
        ratings=ratings,
        rate=rate,
        batches=BatchService(batch_repository, runner, queue, audit, repository, store, resumes, ratings),
    )
