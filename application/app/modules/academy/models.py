"""All tables of the module."""

from datetime import date, datetime

from service_kit.columns import created, owner, primary_id, serial_id, updated
from service_kit.db import Base
from sqlalchemy import Boolean, Date, Index, Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column


class Resource(Base):
    """A PDF file or a web link a staff member keeps. The owner is a participant ID, so no foreign key."""

    __tablename__ = "academy_resource"

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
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


class Category(Base):
    """A course category; one level of nesting through parent_id, empty for a top-level category."""

    __tablename__ = "academy_category"

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    parent_id: Mapped[str] = mapped_column(Text, default="", index=True)
    name: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort: Mapped[int] = mapped_column(Integer, default=0)


class CourseStatus(Base):
    """A step in the course approval flow; the flags say what the status means for catalog and author."""

    __tablename__ = "academy_course_status"

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    key: Mapped[str] = mapped_column(Text, unique=True)
    label: Mapped[str] = mapped_column(Text)
    tone: Mapped[str] = mapped_column(Text)
    sort: Mapped[int] = mapped_column(Integer, default=0)
    in_catalog: Mapped[bool] = mapped_column(Boolean, default=False)
    author_can_edit: Mapped[bool] = mapped_column(Boolean, default=False)
    is_initial: Mapped[bool] = mapped_column(Boolean, default=False)
    awaiting_review: Mapped[bool] = mapped_column(Boolean, default=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Course(Base):
    """A course a staff member writes: ordered lessons, a draft until published. The owner is a participant ID."""

    __tablename__ = "academy_course"

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    owner_id: Mapped[str] = mapped_column(Text, index=True)
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, default="")
    category_id: Mapped[str] = mapped_column(Text, default="")  # a Category ID, empty for none
    status_id: Mapped[str] = mapped_column(Text)  # a CourseStatus ID
    version: Mapped[int] = mapped_column(Integer, default=0)  # times published; Admin courses only
    draft_of: Mapped[str] = mapped_column(Text, default="")  # the live Course ID, if this row holds its changes
    starts_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    ends_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()


class StatusTransition(Base):
    """A move from one status to another that a role may make; some moves need written feedback."""

    __tablename__ = "academy_status_transition"

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    action: Mapped[str] = mapped_column(Text)
    label: Mapped[str] = mapped_column(Text)
    from_status_id: Mapped[str] = mapped_column(Text, index=True)  # a CourseStatus ID
    to_status_id: Mapped[str] = mapped_column(Text)  # a CourseStatus ID
    role: Mapped[str] = mapped_column(Text)  # author, reviewer or admin
    needs_feedback: Mapped[bool] = mapped_column(Boolean, default=False)
    sort: Mapped[int] = mapped_column(Integer, default=0)


class ReviewEvent(Base):
    """One recorded move of a course between statuses. IDs are plain text, so no foreign keys."""

    __tablename__ = "academy_review_event"

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    course_id: Mapped[str] = mapped_column(Text, index=True)
    actor_id: Mapped[str] = mapped_column(Text)  # a participant ID
    action: Mapped[str] = mapped_column(Text)
    from_status_id: Mapped[str] = mapped_column(Text)
    to_status_id: Mapped[str] = mapped_column(Text)
    feedback: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = created()


class CourseReviewer(Base):
    """A reviewer assigned to a course. Both IDs are plain text, so no foreign keys."""

    __tablename__ = "academy_course_reviewer"
    __table_args__ = (UniqueConstraint("course_id", "reviewer_id",
                                       name="uq_academy_course_reviewer_course_id_reviewer_id"),)

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    course_id: Mapped[str] = mapped_column(Text, index=True)
    reviewer_id: Mapped[str] = mapped_column(Text, index=True)  # a participant ID


class Topic(Base):
    """A folder of lessons in a course's outline."""

    __tablename__ = "academy_topic"

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    course_id: Mapped[str] = owner("academy_course")
    position: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(Text)


class Lesson(Base):
    """One page of a course."""

    __tablename__ = "academy_lesson"

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    course_id: Mapped[str] = owner("academy_course")
    topic_id: Mapped[str] = mapped_column(Text, default="")  # empty: above the topics
    position: Mapped[int] = mapped_column(Integer)  # within its topic
    title: Mapped[str] = mapped_column(Text)
    content: Mapped[str] = mapped_column(Text, default="")  # the editor's blocks as JSON, empty for none
    origin_id: Mapped[str] = mapped_column(Text, default="")  # in a draft, the live Lesson ID it was copied from


class LessonResource(Base):
    """A resource a lesson's content uses, kept beside the content so it can be searched."""

    __tablename__ = "academy_lesson_resource"

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    lesson_id: Mapped[str] = owner("academy_lesson")
    resource_id: Mapped[str] = mapped_column(Text, index=True)


class Image(Base):
    """A picture or video uploaded into a course's lessons. A draft's uploads belong to the live course."""

    __tablename__ = "academy_image"

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    course_id: Mapped[str] = mapped_column(Text, index=True)
    content_type: Mapped[str] = mapped_column(Text)


class ImportJob(Base):
    """A PDF being turned into the topics and lessons of a course. The owner is a participant ID."""

    __tablename__ = "academy_import"

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    course_id: Mapped[str] = owner("academy_course")
    owner_id: Mapped[str] = mapped_column(Text)
    who: Mapped[str] = mapped_column(Text, default="")  # the audit label of whoever started it
    filename: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(Text, default="queued")  # queued, processing, done or failed
    error_code: Mapped[str] = mapped_column(Text, default="")
    topics: Mapped[int] = mapped_column(Integer, default=0)
    lessons: Mapped[int] = mapped_column(Integer, default=0)
    plain: Mapped[int] = mapped_column(Integer, default=0)  # lessons that kept the PDF's own text
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()


class Enrolment(Base):
    """A learner's place in a course. The learner is a participant ID, so no foreign key."""

    __tablename__ = "academy_enrolment"
    __table_args__ = (UniqueConstraint("learner_id", "course_id", name="uq_academy_enrolment_learner_id_course_id"),)

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    learner_id: Mapped[str] = mapped_column(Text, index=True)
    course_id: Mapped[str] = owner("academy_course")
    state: Mapped[str] = mapped_column(Text, default="enrolled")  # enrolled, in_progress, paused, unenrolled
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()


class LessonProgress(Base):
    """A lesson an enrolment has done. The lesson ID is plain text, so progress can outlive nothing but its enrolment."""

    __tablename__ = "academy_lesson_progress"
    __table_args__ = (UniqueConstraint("enrolment_id", "lesson_id",
                                       name="uq_academy_lesson_progress_enrolment_id_lesson_id"),)

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    enrolment_id: Mapped[str] = owner("academy_enrolment")
    lesson_id: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created()


class Rating(Base):
    """A staff member's 1 to 5 stars and comment on a course or a resource. The rater and target are plain IDs."""

    __tablename__ = "academy_rating"
    __table_args__ = (UniqueConstraint("rater_id", "target_kind", "target_id",
                                       name="uq_academy_rating_rater_id_target_kind_target_id"),
                      Index("ix_academy_rating_target_kind_target_id", "target_kind", "target_id"))

    id: Mapped[str] = primary_id()

    pk: Mapped[int] = serial_id()
    rater_id: Mapped[str] = mapped_column(Text)
    target_kind: Mapped[str] = mapped_column(Text)  # "course" or "resource"
    target_id: Mapped[str] = mapped_column(Text)
    stars: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = created()
    updated_at: Mapped[datetime] = updated()
