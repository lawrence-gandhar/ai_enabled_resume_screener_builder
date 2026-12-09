"""All tables of the module."""

from datetime import datetime

from service_kit.columns import created, primary_id, serial_id
from service_kit.db import Base
from sqlalchemy import Text
from sqlalchemy.orm import Mapped, mapped_column


class StaffDocumentVisible(Base):
    """A document staff may download. The document belongs to another module, so no foreign key."""

    __tablename__ = "staff_document_visible"

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    document_id: Mapped[str] = mapped_column(Text, unique=True)
    created_at: Mapped[datetime] = created()
