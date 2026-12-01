"""All tables of the module."""

from datetime import datetime

from pgvector.sqlalchemy import Vector
from service_kit.db import Base
from sqlalchemy import JSON, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.modules.resume_builder.columns import created, new_id, now, owner, primary_id, updated
from app.modules.resume_builder.llm.base import EMBEDDING_SIZE
from app.modules.resume_builder.matching import models as rating_models  # noqa: F401  registers tables
from app.modules.resume_builder.people import models as people_models  # noqa: F401  registers tables


class Resume(Base):
    __tablename__ = "resume"

    id: Mapped[str] = primary_id()
    filename: Mapped[str] = mapped_column(String(200))
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    size: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    error_code: Mapped[str] = mapped_column(String(50), default="")
    candidate_name: Mapped[str] = mapped_column(String(150), default="")
    candidate_email: Mapped[str] = mapped_column(String(200), default="")
    text: Mapped[str] = mapped_column(Text, default="")
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    person_id: Mapped[str | None] = mapped_column(
        String(32), ForeignKey("person.id", ondelete="SET NULL"), nullable=True, index=True)
    extracted: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # what was read from this file
    unverified: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()

    @property
    def is_read(self) -> bool:
        """Its details are stored, so the file is never read again."""
        return self.status == "ready" and self.extracted is not None

    @property
    def display_name(self) -> str:
        return self.candidate_name or self.filename


class ResumeChunk(Base):
    __tablename__ = "resume_chunk"

    id: Mapped[str] = primary_id()
    resume_id: Mapped[str] = owner("resume")
    position: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(String(100))  # vectors from different models are never compared
    embedding = mapped_column(Vector(EMBEDDING_SIZE))


class Requirement(Base):
    __tablename__ = "requirement"

    id: Mapped[str] = primary_id()
    title: Mapped[str] = mapped_column(String(150))
    description: Mapped[str] = mapped_column(Text, default="")
    must_have: Mapped[list] = mapped_column(JSON, default=list)
    nice_to_have: Mapped[list] = mapped_column(JSON, default=list)
    min_years: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pass_score: Mapped[int] = mapped_column(Integer, default=7)
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()


class MatchRun(Base):
    __tablename__ = "match_run"

    id: Mapped[str] = primary_id()
    requirement_id: Mapped[str] = owner("requirement")
    status: Mapped[str] = mapped_column(String(20), default="queued")
    error_code: Mapped[str] = mapped_column(String(50), default="")
    total: Mapped[int] = mapped_column(Integer, default=0)
    done: Mapped[int] = mapped_column(Integer, default=0)
    criteria: Mapped[list] = mapped_column(JSON, default=list)  # as they were when the run started
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()


class MatchResult(Base):
    __tablename__ = "match_result"

    id: Mapped[str] = primary_id()
    run_id: Mapped[str] = owner("match_run")
    resume_id: Mapped[str] = owner("resume")
    similarity: Mapped[float] = mapped_column(Float, default=0.0)
    assessed: Mapped[bool] = mapped_column(default=False)
    score: Mapped[int | None] = mapped_column(Integer, nullable=True)
    verdicts: Mapped[list] = mapped_column(JSON, default=list)
    error_code: Mapped[str] = mapped_column(String(50), default="")


class TailoredCV(Base):
    __tablename__ = "tailored_cv"
    __table_args__ = (UniqueConstraint("requirement_id", "resume_id", name="uq_tailored_cv_pair"),)

    id: Mapped[str] = primary_id()
    requirement_id: Mapped[str] = owner("requirement")
    resume_id: Mapped[str] = owner("resume")
    status: Mapped[str] = mapped_column(String(20), default="queued")
    error_code: Mapped[str] = mapped_column(String(50), default="")
    content: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    removed: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()
