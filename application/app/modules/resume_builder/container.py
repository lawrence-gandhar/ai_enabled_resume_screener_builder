"""Wires the module's services. Web and worker both build them here."""

from dataclasses import dataclass

from service_kit.audit.service import AuditService
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modules.resume_builder.settings import ResumeBuilderSettings as Settings
from app.modules.resume_builder.cv.render import PdfRenderer
from app.modules.resume_builder.cv.service import CVService
from app.modules.resume_builder.jobs import JobQueue
from app.modules.resume_builder.llm.base import Embedder, LanguageModel
from app.modules.resume_builder.llm.ollama import OllamaClient
from app.modules.resume_builder.matching.judge import Judge
from app.modules.resume_builder.matching.rate_job import RateJob
from app.modules.resume_builder.matching.ratings import RatingService
from app.modules.resume_builder.matching.repository import RatingRepository
from app.modules.resume_builder.matching.service import MatchService
from app.modules.resume_builder.people.extractor import Extractor
from app.modules.resume_builder.people.profile import ProfileBuilder
from app.modules.resume_builder.people.repository import PeopleRepository
from app.modules.resume_builder.people.resolver import PersonResolver
from app.modules.resume_builder.people.service import PeopleService
from app.modules.resume_builder.repository import Repository
from app.modules.resume_builder.requirements.service import RequirementService
from app.modules.resume_builder.resumes.files import FileStore
from app.modules.resume_builder.resumes.ingest import IngestJob
from app.modules.resume_builder.resumes.service import ResumeService
from app.modules.resume_builder.resumes.vectors import SqlVectorStore, VectorStore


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

    async def run_job(self, kind: str, item_id: str) -> None:
        jobs = {"ingest": self.ingest.run, "match": self.matches.run, "cv": self.cvs.run, "rate": self.rate.run}
        await jobs[kind](item_id)


def ollama_client(settings: Settings) -> OllamaClient:
    return OllamaClient(settings.ollama_url, settings.ollama_chat_model, settings.ollama_embed_model,
                        settings.ollama_timeout, settings.ollama_context_size)


def build_services(
    settings: Settings,
    sessions: async_sessionmaker[AsyncSession],
    audit: AuditService,
    *,
    queue: JobQueue,
    embedder: Embedder | None = None,
    model: LanguageModel | None = None,
    vectors: VectorStore | None = None,
) -> Services:
    client = ollama_client(settings)
    embedder, model = embedder or client, model or client
    vectors = vectors or SqlVectorStore(sessions)
    repository, files = Repository(sessions), FileStore(settings.files_path)
    people = PeopleRepository(sessions)
    store, judge = RatingRepository(sessions), Judge(model)
    ratings = RatingService(repository, store, people, queue, audit)
    profiles = ProfileBuilder(people, ratings.person_changed)
    resumes = ResumeService(repository, files, queue, audit, settings, vectors, profiles)
    requirements = RequirementService(repository, audit, ratings.requirement_changed)
    return Services(
        people=PeopleService(people, resumes, audit),
        resumes=resumes,
        requirements=requirements,
        matches=MatchService(repository, requirements, embedder, vectors, judge, queue, audit, settings),
        cvs=CVService(repository, resumes, requirements, model, PdfRenderer(), queue, audit, settings),
        ingest=IngestJob(repository, files, embedder, Extractor(model, settings.text_limit), vectors, settings,
                         PersonResolver(people), profiles),
        audit=audit,
        repository=repository,
        profiles=profiles,
        rating_store=store,
        ratings=ratings,
        rate=RateJob(repository, store, ratings, judge, settings.text_limit),
    )
