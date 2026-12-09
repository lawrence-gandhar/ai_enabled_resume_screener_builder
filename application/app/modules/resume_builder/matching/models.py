"""Saved answers, the scores computed from them, and the progress of each CV's rating."""

from datetime import datetime

from service_kit.columns import created, owner, primary_id, serial_id, updated
from service_kit.db import Base
from sqlalchemy import ForeignKey, Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column


class CriterionAnswer(Base):
    """What one CV shows about one criterion. The file never changes, so this never expires."""

    __tablename__ = "criterion_answer"
    __table_args__ = (UniqueConstraint("resume_id", "key", name="uq_criterion_answer_pair"),)

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    resume_id: Mapped[str] = owner("resume")
    key: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text, default="")
    verdict: Mapped[str] = mapped_column(Text)  # met, partial or not_met
    quote: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = created()


class Rating(Base):
    """A score for a requirement: one row per CV, and one with no CV for the person combined."""

    __tablename__ = "rating"

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    requirement_id: Mapped[str] = owner("requirement")
    person_id: Mapped[str] = owner("person")
    resume_id: Mapped[str | None] = mapped_column(
        Text, ForeignKey("resume.uuid", ondelete="CASCADE"), nullable=True, index=True)
    score: Mapped[int] = mapped_column(Integer)
    met: Mapped[int] = mapped_column(Integer, default=0)
    unchecked: Mapped[int] = mapped_column(Integer, default=0)


class RatingState(Base):
    """A CV chosen for a requirement, and how its rating is going. Without one, nothing is rated."""

    __tablename__ = "rating_state"
    __table_args__ = (UniqueConstraint("requirement_id", "resume_id", name="uq_rating_state_pair"),)

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    requirement_id: Mapped[str] = owner("requirement")
    resume_id: Mapped[str] = owner("resume")
    status: Mapped[str] = mapped_column(Text, default="ready")
    error_code: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()
