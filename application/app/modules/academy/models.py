"""All tables of the module."""

from datetime import datetime

from service_kit.columns import created, owner, primary_id, updated
from service_kit.db import Base
from sqlalchemy import Boolean, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column


class Resource(Base):
    """A PDF file or a web link a staff member keeps. The owner is a participant ID, so no foreign key."""

    __tablename__ = "academy_resource"

    id: Mapped[str] = primary_id()
    owner_id: Mapped[str] = mapped_column(Text, index=True)
    kind: Mapped[str] = mapped_column(Text)  # "file" or "link"
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str] = mapped_column(Text, default="")
    filename: Mapped[str] = mapped_column(Text, default="")
    size: Mapped[int] = mapped_column(Integer, default=0)
    shared: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()


class Course(Base):
    """A course a staff member writes: ordered lessons, a draft until published. The owner is a participant ID."""

    __tablename__ = "academy_course"

    id: Mapped[str] = primary_id()
    owner_id: Mapped[str] = mapped_column(Text, index=True)
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(Text, default="draft")  # "draft" or "published"
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()


class Lesson(Base):
    """One step of a course: a note, a resource, or both. The resource ID is plain text, empty for none."""

    __tablename__ = "academy_lesson"

    id: Mapped[str] = primary_id()
    course_id: Mapped[str] = owner("academy_course")
    position: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(Text)
    note: Mapped[str] = mapped_column(Text, default="")
    resource_id: Mapped[str] = mapped_column(Text, default="")
