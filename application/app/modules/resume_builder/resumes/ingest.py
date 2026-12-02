"""Turns an uploaded file into a read CV: text, details, searchable vectors and a person.

Each step does nothing when its result is already stored, so a step can be repeated after a failure or a restart."""

import asyncio

from ai_kit.chunking import split
from ai_kit.errors import Rejected
from ai_kit.files import FileStore
from ai_kit.graph.outcome import Skip
from ai_kit.jobs import guarded
from ai_kit.llm.base import Embedder
from ai_kit.pdf import extract_text
from ai_kit.vectors import VectorStore

from app.modules.resume_builder.models import Resume
from app.modules.resume_builder.people.extractor import Extractor
from app.modules.resume_builder.people.profile import ProfileBuilder
from app.modules.resume_builder.people.resolver import PersonResolver
from app.modules.resume_builder.people.schema import Extraction
from app.modules.resume_builder.repository import Repository
from app.modules.resume_builder.settings import ResumeBuilderSettings as Settings

STEPS = ("begin", "read_pdf", "extract", "embed", "resolve_profile")


def _useful(found: Extraction) -> bool:
    return bool(found.skills or found.experience or found.education)


class IngestJob:
    def __init__(self, repository: Repository, files: FileStore, embedder: Embedder, extractor: Extractor,
                 vectors: VectorStore, settings: Settings, resolver: PersonResolver,
                 profiles: ProfileBuilder) -> None:
        self._repository, self._files, self._embedder = repository, files, embedder
        self._resolver, self._profiles = resolver, profiles
        self._extractor, self._vectors, self._settings = extractor, vectors, settings

    async def _unread(self, resume_id: str) -> Resume | None:
        """The CV if it still needs reading; None if it is read; Skip if it was deleted."""
        resume = await self._repository.get(Resume, resume_id)
        if resume is None:
            raise Skip
        return None if resume.is_read else resume

    async def begin(self, resume_id: str) -> None:
        if await self._unread(resume_id) is not None:
            await self._repository.change(Resume, resume_id, status="processing", error_code="")

    async def read_pdf(self, resume_id: str) -> None:
        resume = await self._unread(resume_id)
        if resume is None or resume.text:
            return
        text, pages = await asyncio.to_thread(extract_text, self._files.read(resume_id), self._settings.max_pages)
        await self._repository.change(Resume, resume_id, text=text, page_count=pages)

    async def extract(self, resume_id: str) -> None:
        resume = await self._unread(resume_id)
        if resume is None or resume.extracted is not None:
            return
        found, unverified = await self._extractor.read(resume.text)
        if not _useful(found):
            raise Rejected("nothing_read")
        await self._repository.change(Resume, resume_id, extracted=found.model_dump(), unverified=unverified,
                                      candidate_name=found.name, candidate_email=found.email)

    async def embed(self, resume_id: str) -> None:
        resume = await self._unread(resume_id)
        if resume is None:
            return
        chunks = split(resume.text)
        vectors = await self._embedder.embed_documents(chunks)
        await self._vectors.replace(resume_id, self._embedder.model, chunks, vectors)

    async def resolve_profile(self, resume_id: str) -> None:
        resume = await self._unread(resume_id)
        if resume is None:
            return
        person_id = await self._resolver.resolve(resume, Extraction.model_validate(resume.extracted))
        if await self._repository.change(Resume, resume_id, status="ready", error_code="", person_id=person_id):
            await self._profiles.rebuild(person_id)

    async def run(self, resume_id: str) -> None:
        """The whole reading as one job: the steps in order, any failure recorded on the CV."""
        current = await self._repository.get(Resume, resume_id)
        if current is None or current.is_read:
            return

        async def work() -> None:
            try:
                for name in STEPS:
                    await getattr(self, name)(resume_id)
            except Skip:
                return  # deleted while we worked

        await guarded(self._repository, Resume, resume_id, "ingest", work)
