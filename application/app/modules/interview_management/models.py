"""All tables of the module."""

from datetime import datetime

from ai_kit.llm.base import EMBEDDING_SIZE
from pgvector.sqlalchemy import Vector
from service_kit.columns import created, owner, primary_id, updated
from service_kit.db import Base
from sqlalchemy import Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column


class Document(Base):
    __tablename__ = "interview_document"

    id: Mapped[str] = primary_id()
    filename: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(Text, unique=True)
    size: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text, default="new")  # new, queued, processing, ready or failed
    error_code: Mapped[str] = mapped_column(Text, default="")
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    vector_model: Mapped[str] = mapped_column(Text, default="")  # the embedding model behind its vectors
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()


class DocumentChunk(Base):
    __tablename__ = "document_chunk"

    id: Mapped[str] = primary_id()
    document_id: Mapped[str] = owner("interview_document")
    position: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)  # vectors from different models are never compared
    embedding = mapped_column(Vector(EMBEDDING_SIZE))


class DocumentRequirement(Base):
    """A document linked to a requirement. The requirement belongs to another module, so no foreign key."""

    __tablename__ = "document_requirement"
    __table_args__ = (UniqueConstraint("document_id", "requirement_id", name="uq_document_requirement_pair"),)

    id: Mapped[str] = primary_id()
    document_id: Mapped[str] = owner("interview_document")
    requirement_id: Mapped[str] = mapped_column(Text, index=True)
