"""A person and the six kinds of detail kept about them."""

from datetime import datetime

from sqlalchemy import JSON, Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, declared_attr, mapped_column
from service_kit.db import Base

from app.modules.resume_builder.columns import created, owner, primary_id, updated


class Person(Base):
    __tablename__ = "person"

    id: Mapped[str] = primary_id()
    name: Mapped[str] = mapped_column(String(150), default="")
    # Lower case; empty is stored as NULL so that people without an email never clash.
    email: Mapped[str | None] = mapped_column(String(200), unique=True, nullable=True)
    phone: Mapped[str] = mapped_column(String(50), default="")
    location: Mapped[str] = mapped_column(String(150), default="")
    links: Mapped[list] = mapped_column(JSON, default=list)
    headline: Mapped[str] = mapped_column(String(200), default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    locked: Mapped[list] = mapped_column(JSON, default=list)  # fields corrected by hand
    other_emails: Mapped[list] = mapped_column(JSON, default=list)
    profile_version: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()


class ProfileItem:
    """What every detail row carries: where it came from and how it is matched."""

    id: Mapped[str] = primary_id()

    @declared_attr
    def person_id(cls) -> Mapped[str]:
        return owner("person")

    @declared_attr
    def resume_id(cls) -> Mapped[str | None]:
        return mapped_column(String(32), ForeignKey("resume.id", ondelete="SET NULL"), nullable=True, index=True)

    @declared_attr.directive
    def __table_args__(cls):
        return (UniqueConstraint("person_id", "key", name=f"uq_{cls.__tablename__}_person_key"),)

    origin: Mapped[str] = mapped_column(String(2), default="cv")  # cv or ba
    key: Mapped[str] = mapped_column(String(500))
    replaces: Mapped[str] = mapped_column(String(500), default="")  # the CV key a correction stands for
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    added_by: Mapped[str] = mapped_column(String(150), default="")
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()


class PersonSkill(ProfileItem, Base):
    __tablename__ = "person_skill"

    name: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(100), default="")
    years: Mapped[str] = mapped_column(String(20), default="")


class PersonExperience(ProfileItem, Base):
    __tablename__ = "person_experience"

    title: Mapped[str] = mapped_column(String(200))
    employer: Mapped[str] = mapped_column(String(200), default="")
    start: Mapped[str] = mapped_column(String(50), default="")
    end: Mapped[str] = mapped_column(String(50), default="")
    highlights: Mapped[list] = mapped_column(JSON, default=list)


class PersonEducation(ProfileItem, Base):
    __tablename__ = "person_education"

    qualification: Mapped[str] = mapped_column(String(250))
    institution: Mapped[str] = mapped_column(String(250), default="")
    year: Mapped[str] = mapped_column(String(50), default="")


class PersonCertification(ProfileItem, Base):
    __tablename__ = "person_certification"

    name: Mapped[str] = mapped_column(String(250))
    issuer: Mapped[str] = mapped_column(String(200), default="")
    year: Mapped[str] = mapped_column(String(50), default="")


class PersonProject(ProfileItem, Base):
    __tablename__ = "person_project"

    name: Mapped[str] = mapped_column(String(250))
    description: Mapped[str] = mapped_column(Text, default="")
    highlights: Mapped[list] = mapped_column(JSON, default=list)
    technologies: Mapped[list] = mapped_column(JSON, default=list)


class PersonSection(ProfileItem, Base):
    __tablename__ = "person_section"

    heading: Mapped[str] = mapped_column(String(150))
    entry: Mapped[str] = mapped_column(Text, default="")
