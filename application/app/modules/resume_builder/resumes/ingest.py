"""Turns an uploaded file into searchable vectors."""

import asyncio

from app.modules.resume_builder.settings import ResumeBuilderSettings as Settings
from app.modules.resume_builder.errors import Rejected
from app.modules.resume_builder.jobs import guarded
from app.modules.resume_builder.llm.base import Embedder
from app.modules.resume_builder.models import Resume
from app.modules.resume_builder.people.extractor import Extractor
from app.modules.resume_builder.people.profile import ProfileBuilder
from app.modules.resume_builder.people.resolver import PersonResolver
from app.modules.resume_builder.people.schema import Extraction
from app.modules.resume_builder.repository import Repository
from app.modules.resume_builder.resumes.chunking import split
from app.modules.resume_builder.resumes.files import FileStore
from app.modules.resume_builder.resumes.pdf import extract_text
from app.modules.resume_builder.resumes.vectors import VectorStore


def _useful(found: Extraction) -> bool:
    return bool(found.skills or found.experience or found.education)


class IngestJob:
    def __init__(self, repository: Repository, files: FileStore, embedder: Embedder, extractor: Extractor,
                 vectors: VectorStore, settings: Settings, resolver: PersonResolver,
                 profiles: ProfileBuilder) -> None:
        self._repository, self._files, self._embedder = repository, files, embedder
        self._resolver, self._profiles = resolver, profiles
        self._extractor, self._vectors, self._settings = extractor, vectors, settings

    async def run(self, resume_id: str) -> None:
        current = await self._repository.get(Resume, resume_id)
        if current is None or current.is_read:
            return

        async def work() -> None:
            data = self._files.read(resume_id)
            text, pages = await asyncio.to_thread(extract_text, data, self._settings.max_pages)
            chunks = split(text)
            vectors = await self._embedder.embed_documents(chunks)
            found, unverified = await self._extractor.read(text)
            if not _useful(found):
                raise Rejected("nothing_read")
            resume = await self._repository.get(Resume, resume_id)
            if resume is None:
                return  # deleted while we worked
            person_id = await self._resolver.resolve(resume, found)
            await self._vectors.replace(resume_id, self._embedder.model, chunks, vectors)
            await self._repository.change(
                Resume, resume_id, text=text, page_count=pages, status="ready", error_code="",
                extracted=found.model_dump(), unverified=unverified,
                person_id=person_id, candidate_name=found.name[:150], candidate_email=found.email[:200])
            await self._profiles.rebuild(person_id)

        await guarded(self._repository, Resume, resume_id, "ingest", work)
