"""All tables of the module."""

from datetime import datetime

from service_kit.columns import created, owner, primary_id, updated
from service_kit.db import Base
from sqlalchemy import Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column


class StaffDomain(Base):
    """A subject the Admin made. Every requirement is also a domain, but needs no row."""

    __tablename__ = "staff_domain"

    id: Mapped[str] = primary_id()
    name: Mapped[str] = mapped_column(Text, unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()


class StaffDomainTest(Base):
    """A requirement's test put under a subject. The requirement belongs to another module, so no foreign key."""

    __tablename__ = "staff_domain_test"
    __table_args__ = (UniqueConstraint("domain_id", "requirement_id", name="uq_staff_domain_test_pair"),)

    id: Mapped[str] = primary_id()
    domain_id: Mapped[str] = owner("staff_domain")
    requirement_id: Mapped[str] = mapped_column(Text, index=True)


class StaffDocumentVisible(Base):
    """A document staff may download. The document belongs to another module, so no foreign key."""

    __tablename__ = "staff_document_visible"

    id: Mapped[str] = primary_id()
    document_id: Mapped[str] = mapped_column(Text, unique=True)
    created_at: Mapped[datetime] = created()
