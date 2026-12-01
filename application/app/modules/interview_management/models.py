"""All tables of the module."""

from datetime import datetime

from ai_kit.llm.base import EMBEDDING_SIZE
from pgvector.sqlalchemy import Vector
from service_kit.columns import created, new_id, owner, primary_id, updated
from service_kit.db import Base
from sqlalchemy import JSON, Boolean, Integer, Text, UniqueConstraint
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


class Question(Base):
    """A multiple-choice question for a requirement, with the text that supports its answer."""

    __tablename__ = "interview_question"
    __table_args__ = (UniqueConstraint("requirement_id", "key", name="uq_interview_question_key"),)

    id: Mapped[str] = primary_id()
    requirement_id: Mapped[str] = mapped_column(Text, index=True)  # another module's, so no foreign key
    line: Mapped[str] = mapped_column(Text)  # the requirement line it tests
    text: Mapped[str] = mapped_column(Text)
    key: Mapped[str] = mapped_column(Text)  # tells repeats apart
    options: Mapped[list] = mapped_column(JSON)
    correct: Mapped[int] = mapped_column(Integer)  # position in options, from 0
    marks: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(Text, default="draft")  # draft, approved or rejected
    quote: Mapped[str] = mapped_column(Text)
    passage: Mapped[str] = mapped_column(Text)
    # Cleared when the document is deleted; the name and the text stay.
    document_id: Mapped[str | None] = mapped_column(Text, nullable=True, index=True)
    document_name: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()


class GenerationRun(Base):
    """One press of Generate and how far it got."""

    __tablename__ = "question_run"

    id: Mapped[str] = primary_id()
    requirement_id: Mapped[str] = mapped_column(Text, index=True)
    requested: Mapped[int] = mapped_column(Integer)
    added: Mapped[int] = mapped_column(Integer, default=0)
    discarded: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(Text, default="queued")
    error_code: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()


class Participant(Base):
    """A staff member or candidate who may sign in to the test portal."""

    __tablename__ = "interview_participant"

    id: Mapped[str] = primary_id()
    username: Mapped[str] = mapped_column(Text, unique=True)  # stored normalised
    name: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)  # staff or candidate
    password_hash: Mapped[str] = mapped_column(Text)
    # What a signed-in session holds. A new one ends every earlier session.
    session_stamp: Mapped[str] = mapped_column(Text, unique=True, default=new_id)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()


class Assignment(Base):
    """A participant given a requirement's test. Its ID is the test link."""

    __tablename__ = "interview_assignment"
    __table_args__ = (UniqueConstraint("participant_id", "requirement_id", name="uq_interview_assignment_pair"),)

    id: Mapped[str] = primary_id()
    participant_id: Mapped[str] = owner("interview_participant")
    requirement_id: Mapped[str] = mapped_column(Text, index=True)  # another module's, so no foreign key
    created_at: Mapped[datetime] = created()
