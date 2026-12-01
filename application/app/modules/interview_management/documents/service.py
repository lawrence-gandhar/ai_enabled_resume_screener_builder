"""Uploading, vectorizing and deleting documents."""

from __future__ import annotations

import hashlib

from ai_kit.errors import Rejected
from ai_kit.files import FileStore, check_pdf, clean_filename
from ai_kit.jobs import JobQueue, is_busy, submit
from ai_kit.llm.base import Embedder
from ai_kit.vectors import VectorStore
from service_kit.audit.service import AuditService
from service_kit.columns import new_id
from service_kit.errors import AppError, ErrorCode
from sqlalchemy.exc import IntegrityError

from app.modules.interview_management.models import Document
from app.modules.interview_management.repository import Repository
from app.modules.interview_management.settings import InterviewSettings


class DocumentService:
    def __init__(self, repository: Repository, files: FileStore, queue: JobQueue, audit: AuditService,
                 settings: InterviewSettings, vectors: VectorStore, embedder: Embedder) -> None:
        self._repository, self._files, self._queue = repository, files, queue
        self._audit, self._settings = audit, settings
        self._vectors, self._embedder = vectors, embedder

    async def list(self) -> list[Document]:
        return await self._repository.find(Document, order=Document.created_at.desc())

    async def get(self, document_id: str) -> Document:
        document = await self._repository.get(Document, document_id)
        if document is None:
            raise AppError(ErrorCode.NOT_FOUND, "That document no longer exists", 404)
        return document

    async def upload(self, actor: str, filename: str, data: bytes) -> Document:
        """Store the file only; the model runs when someone presses Vectorize."""
        check_pdf(data, self._settings.max_upload_mb)
        digest = hashlib.sha256(data).hexdigest()
        if await self._repository.find(Document, Document.sha256 == digest):
            raise Rejected("duplicate")
        document = Document(id=new_id(), filename=clean_filename(filename), sha256=digest, size=len(data))
        self._files.save(document.id, data)
        try:
            await self._repository.add(document)
        except IntegrityError:
            self._files.delete(document.id)
            raise Rejected("duplicate") from None
        await self._log(actor, "upload", document)
        return await self.get(document.id)

    def needs_vectors(self, document: Document) -> bool:
        """Not waiting already, and without vectors from the current embedding model."""
        current = document.status == "ready" and document.vector_model == self._embedder.model
        return not current and not is_busy(document)

    async def vectorize(self, actor: str, document_ids: list[str]) -> int:
        """Queue each document that needs vectors. Returns how many."""
        queued = 0
        for document_id in dict.fromkeys(document_ids):
            document = await self._repository.get(Document, document_id)
            if document is None or not self.needs_vectors(document):
                continue
            await self._repository.change(Document, document_id, status="queued", error_code="")
            await self._log(actor, "vectorize", document)
            await submit(self._queue, self._repository, document, "vectorize")
            queued += 1
        return queued

    async def delete(self, actor: str, document_id: str) -> Document:
        document = await self.get(document_id)
        await self._vectors.delete(document_id)
        await self._repository.delete_document(document_id)
        self._files.delete(document_id)
        await self._log(actor, "delete", document)
        return document

    async def _log(self, actor: str, action: str, document: Document) -> None:
        await self._audit.record(actor, f"document.{action}", document.filename, "success",
                                 {"document_id": document.id})
