"""Uploading and managing resumes."""

from __future__ import annotations

import hashlib
from pathlib import PurePosixPath

from service_kit.audit.service import AuditService
from service_kit.errors import AppError, ErrorCode
from sqlalchemy.exc import IntegrityError

from app.modules.resume_builder.settings import ResumeBuilderSettings as Settings
from app.modules.resume_builder.errors import Rejected
from app.modules.resume_builder.jobs import JobQueue, is_busy, submit
from app.modules.resume_builder.models import Resume, new_id
from app.modules.resume_builder.people.profile import ProfileBuilder
from app.modules.resume_builder.repository import Repository
from app.modules.resume_builder.resumes.files import FileStore
from app.modules.resume_builder.resumes.vectors import VectorStore


def clean_filename(name: str) -> str:
    name = PurePosixPath(name.replace("\\", "/")).name
    return "".join(c for c in name if c.isprintable())[:200] or "resume.pdf"


class ResumeService:
    def __init__(self, repository: Repository, files: FileStore, queue: JobQueue, audit: AuditService,
                 settings: Settings, vectors: VectorStore, profiles: ProfileBuilder) -> None:
        self._repository, self._files, self._queue = repository, files, queue
        self._vectors, self._profiles = vectors, profiles
        self._audit, self._settings = audit, settings

    async def list(self) -> list[Resume]:
        return await self._repository.find(Resume, order=Resume.created_at.desc())

    async def get(self, resume_id: str) -> Resume:
        resume = await self._repository.get(Resume, resume_id)
        if resume is None:
            raise AppError(ErrorCode.NOT_FOUND, "That resume no longer exists", 404)
        return resume

    async def upload(self, actor: str, filename: str, data: bytes) -> Resume:
        if len(data) > self._settings.max_upload_mb * 1024 * 1024:
            raise Rejected("too_large")
        if not data.startswith(b"%PDF-"):
            raise Rejected("not_pdf")
        digest = hashlib.sha256(data).hexdigest()
        if await self._repository.find(Resume, Resume.sha256 == digest):
            raise Rejected("duplicate")
        resume = Resume(id=new_id(), filename=clean_filename(filename), sha256=digest, size=len(data), status="new")
        self._files.save(resume.id, data)
        try:
            await self._repository.add(resume)
        except IntegrityError:
            self._files.delete(resume.id)
            raise Rejected("duplicate") from None
        await self._audit.record(actor, "resume.upload", resume.filename, "success", {"resume_id": resume.id})
        return await self.get(resume.id)

    async def analyze(self, actor: str, resume_ids: list[str]) -> int:
        """Queue a reading of each CV that was never read and is not waiting. Returns how many."""
        queued = 0
        for resume_id in dict.fromkeys(resume_ids):
            resume = await self._repository.get(Resume, resume_id)
            if resume is None or resume.is_read or is_busy(resume):
                continue
            await self._repository.change(Resume, resume_id, status="queued", error_code="")
            await self._audit.record(actor, "resume.analyze", resume.filename, "success", {"resume_id": resume_id})
            await submit(self._queue, self._repository, resume, "ingest")
            queued += 1
        return queued

    async def original(self, actor: str, person_id: str, resume_id: str) -> tuple[str, bytes]:
        """The uploaded file, only through the person it belongs to."""
        resume = await self.get(resume_id)
        if resume.person_id != person_id:
            raise AppError(ErrorCode.NOT_FOUND, "That CV no longer exists", 404)
        data = self._files.read(resume_id)
        await self._audit.record(actor, "resume.download", resume.filename, "success", {"resume_id": resume_id})
        return resume.filename, data

    async def delete(self, actor: str, resume_id: str) -> Resume:
        resume = await self.get(resume_id)
        await self._vectors.delete(resume_id)
        await self._repository.delete_resume(resume_id)
        self._files.delete(resume_id)
        if resume.person_id:
            await self._profiles.rebuild(resume.person_id)
        await self._audit.record(actor, "resume.delete", resume.filename, "success", {"resume_id": resume_id})
        return resume
