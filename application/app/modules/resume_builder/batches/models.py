"""A batch of CVs analyzed or rated together, and how far it has got."""

from datetime import datetime

from ai_kit.graph.runner import UNFINISHED
from service_kit.columns import created, owner, primary_id, serial_id, updated
from service_kit.db import Base
from sqlalchemy import JSON, Boolean, DateTime, Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column


class AnalysisBatch(Base):
    __tablename__ = "analysis_batch"

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    kind: Mapped[str] = mapped_column(Text)  # analyze or rate
    requirement_ids: Mapped[list] = mapped_column(JSON, default=list)
    resume_ids: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(Text, default="pending")  # pending, processing, paused, completed, partial, failed
    paused: Mapped[bool] = mapped_column(Boolean, default=False)
    done: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    @property
    def total(self) -> int:
        return len(self.resume_ids)

    @property
    def is_unfinished(self) -> bool:
        return self.status in UNFINISHED


class BatchItem(Base):
    """What one CV of a batch is doing right now. Written as the worker moves, only to be shown to the Admin."""

    __tablename__ = "batch_item"
    __table_args__ = (UniqueConstraint("batch_id", "resume_id", name="uq_batch_item"),)

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    batch_id: Mapped[str] = owner("analysis_batch")
    resume_id: Mapped[str] = mapped_column(Text)
    step: Mapped[str] = mapped_column(Text, default="")  # a step name, empty before the first one
    state: Mapped[str] = mapped_column(Text, default="waiting")  # waiting, running, retrying, paused, done, failed, skipped
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    error_code: Mapped[str] = mapped_column(Text, default="")
    detail: Mapped[str] = mapped_column(Text, default="")  # what the step is doing inside, e.g. judging part 2 of 3
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # when this step began
    updated_at: Mapped[datetime] = updated()
