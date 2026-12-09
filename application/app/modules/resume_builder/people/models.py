"""A person and the six kinds of detail kept about them."""

from datetime import datetime

from service_kit.columns import created, owner, primary_id, serial_id, updated
from service_kit.db import Base
from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, declared_attr, mapped_column

# Emails are in a unique index, which cannot hold text of any size.
EMAIL_LENGTH = 200


class Person(Base):
    __tablename__ = "person"

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    name: Mapped[str] = mapped_column(Text, default="")
    # Lower case; empty is stored as NULL so that people without an email never clash.
    email: Mapped[str | None] = mapped_column(Text, unique=True, nullable=True)
    phone: Mapped[str] = mapped_column(Text, default="")
    location: Mapped[str] = mapped_column(Text, default="")
    links: Mapped[list] = mapped_column(JSON, default=list)
    headline: Mapped[str] = mapped_column(Text, default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    locked: Mapped[list] = mapped_column(JSON, default=list)  # fields corrected by hand
    other_emails: Mapped[list] = mapped_column(JSON, default=list)
    profile_version: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()


class PersonIemsProfile(Base):
    """What IEMS last sent about a person, whole, so nothing it says is lost and the profile can be read again
    differently later. One row per person; fetching again replaces it. The expiring photo link is not kept."""

    __tablename__ = "person_iems_profile"

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    person_id: Mapped[str] = mapped_column(Text, ForeignKey("person.uuid", ondelete="CASCADE"), unique=True)
    data: Mapped[dict] = mapped_column(JSON().with_variant(JSONB(), "postgresql"))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()


class ProfileItem:
    """What every detail row carries: where it came from and how it is matched."""

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()

    @declared_attr
    def person_id(cls) -> Mapped[str]:
        return owner("person")

    @declared_attr
    def resume_id(cls) -> Mapped[str | None]:
        return mapped_column(Text, ForeignKey("resume.uuid", ondelete="SET NULL"), nullable=True, index=True)

    @declared_attr.directive
    def __table_args__(cls):
        return (UniqueConstraint("person_id", "key", name=f"uq_{cls.__tablename__}_person_key"),)

    origin: Mapped[str] = mapped_column(Text, default="cv")  # cv or ba
    key: Mapped[str] = mapped_column(Text)
    replaces: Mapped[str] = mapped_column(Text, default="")  # the CV key a correction stands for
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    added_by: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()


class PersonSkill(ProfileItem, Base):
    __tablename__ = "person_skill"

    name: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(Text, default="")
    years: Mapped[str] = mapped_column(Text, default="")


class PersonExperience(ProfileItem, Base):
    __tablename__ = "person_experience"

    title: Mapped[str] = mapped_column(Text)
    employer: Mapped[str] = mapped_column(Text, default="")
    start: Mapped[str] = mapped_column(Text, default="")
    end: Mapped[str] = mapped_column(Text, default="")
    highlights: Mapped[list] = mapped_column(JSON, default=list)


class PersonEducation(ProfileItem, Base):
    __tablename__ = "person_education"

    qualification: Mapped[str] = mapped_column(Text)
    institution: Mapped[str] = mapped_column(Text, default="")
    year: Mapped[str] = mapped_column(Text, default="")


class PersonCertification(ProfileItem, Base):
    __tablename__ = "person_certification"

    name: Mapped[str] = mapped_column(Text)
    issuer: Mapped[str] = mapped_column(Text, default="")
    year: Mapped[str] = mapped_column(Text, default="")


class PersonProject(ProfileItem, Base):
    __tablename__ = "person_project"

    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, default="")
    highlights: Mapped[list] = mapped_column(JSON, default=list)
    technologies: Mapped[list] = mapped_column(JSON, default=list)


class PersonSection(ProfileItem, Base):
    __tablename__ = "person_section"

    heading: Mapped[str] = mapped_column(Text)
    entry: Mapped[str] = mapped_column(Text, default="")
