"""A batch of CVs analyzed or rated together, and how far it has got."""

from datetime import datetime

from service_kit.columns import created, primary_id, updated
from service_kit.db import Base
from sqlalchemy import JSON, Boolean, DateTime, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

UNFINISHED = ("pending", "processing", "paused")


class AnalysisBatch(Base):
    __tablename__ = "analysis_batch"

    id: Mapped[str] = primary_id()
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
