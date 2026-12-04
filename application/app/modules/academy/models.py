"""All tables of the module."""

from datetime import datetime

from service_kit.columns import created, primary_id, updated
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
