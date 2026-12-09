"""All tables of the module."""

from datetime import datetime

from ai_kit.llm.base import EMBEDDING_SIZE
from pgvector.sqlalchemy import Vector
from service_kit.columns import created, new_id, owner, primary_id, serial_id, updated
from service_kit.db import Base
from sqlalchemy import JSON, Boolean, DateTime, Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column


class Document(Base):
    __tablename__ = "interview_document"

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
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

    pk: Mapped[int] = serial_id()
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

    pk: Mapped[int] = serial_id()
    document_id: Mapped[str] = owner("interview_document")
    requirement_id: Mapped[str] = mapped_column(Text, index=True)


class Question(Base):
    """A multiple-choice question for a requirement, with the text that supports its answer."""

    __tablename__ = "interview_question"
    __table_args__ = (UniqueConstraint("requirement_id", "key", name="uq_interview_question_key"),)

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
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

    pk: Mapped[int] = serial_id()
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

    pk: Mapped[int] = serial_id()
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

    pk: Mapped[int] = serial_id()
    participant_id: Mapped[str] = owner("interview_participant")
    requirement_id: Mapped[str] = mapped_column(Text, index=True)  # another module's, so no foreign key
    created_at: Mapped[datetime] = created()


class ExamSetup(Base):
    """How a requirement's test is set up, and whether it may be started."""

    __tablename__ = "interview_test"

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    requirement_id: Mapped[str] = mapped_column(Text, unique=True)  # another module's, so no foreign key
    question_count: Mapped[int] = mapped_column(Integer)
    minutes: Mapped[int] = mapped_column(Integer)
    pass_rating: Mapped[int] = mapped_column(Integer)
    is_open: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()


class Attempt(Base):
    """One participant's go at a test. It keeps its own copy of everything, so a result never changes."""

    __tablename__ = "interview_attempt"
    # Attempts belong to the person and the requirement: a new link gives no new try.
    __table_args__ = (UniqueConstraint("participant_id", "requirement_id", "number",
                                       name="uq_interview_attempt_number"),)

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    participant_id: Mapped[str] = owner("interview_participant")
    requirement_id: Mapped[str] = mapped_column(Text, index=True)
    requirement_title: Mapped[str] = mapped_column(Text)
    number: Mapped[int] = mapped_column(Integer)  # from 1
    minutes: Mapped[int] = mapped_column(Integer)
    pass_rating: Mapped[int] = mapped_column(Integer)
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, default="open")  # open, submitted or expired
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    marks: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total: Mapped[int] = mapped_column(Integer)
    rating_tenths: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 75 is 7.5 out of 10
    retake_allowed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = created()  # when it was started
    updated_at: Mapped[datetime] = updated()


class AttemptQuestion(Base):
    """A question as it was put in one attempt, and the answer chosen."""

    __tablename__ = "interview_attempt_question"

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    attempt_id: Mapped[str] = owner("interview_attempt")
    position: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    options: Mapped[list] = mapped_column(JSON)  # in the order shown
    correct: Mapped[int] = mapped_column(Integer)
    marks: Mapped[int] = mapped_column(Integer)
    chosen: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Where the question came from, copied so staff can read it later; empty on attempts that began before this.
    passage: Mapped[str] = mapped_column(Text, default="")
    quote: Mapped[str] = mapped_column(Text, default="")
    document_id: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    document_name: Mapped[str] = mapped_column(Text, default="")
