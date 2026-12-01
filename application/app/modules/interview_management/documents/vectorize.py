"""Turns a stored document into searchable vectors."""

import asyncio

from ai_kit.chunking import split
from ai_kit.files import FileStore
from ai_kit.jobs import guarded
from ai_kit.llm.base import Embedder
from ai_kit.pdf import extract_text
from ai_kit.vectors import VectorStore

from app.modules.interview_management.models import Document
from app.modules.interview_management.repository import Repository
from app.modules.interview_management.settings import InterviewSettings


class VectorizeJob:
    def __init__(self, repository: Repository, files: FileStore, embedder: Embedder, vectors: VectorStore,
                 settings: InterviewSettings) -> None:
        self._repository, self._files, self._embedder = repository, files, embedder
        self._vectors, self._settings = vectors, settings

    async def run(self, document_id: str) -> None:
        current = await self._repository.get(Document, document_id)
        if current is None or (current.status == "ready" and current.vector_model == self._embedder.model):
            return

        async def work() -> None:
            data = self._files.read(document_id)
            text, pages = await asyncio.to_thread(extract_text, data, self._settings.interview_max_pages)
            chunks = split(text)
            vectors = await self._embedder.embed_documents(chunks)
            if await self._repository.get(Document, document_id) is None:
                return  # deleted while we worked
            await self._vectors.replace(document_id, self._embedder.model, chunks, vectors)
            if not await self._repository.change(Document, document_id, status="ready", error_code="",
                                                 page_count=pages, vector_model=self._embedder.model):
                await self._vectors.delete(document_id)

        await guarded(self._repository, Document, document_id, "vectorize", work)
