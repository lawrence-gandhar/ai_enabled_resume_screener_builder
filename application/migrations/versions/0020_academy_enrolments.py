"""academy: enrolments and lesson progress"""

import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"


def _text(name: str) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=False)


def _time(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def upgrade() -> None:
    op.create_table("academy_enrolment", _text("id"), _text("learner_id"), _text("course_id"), _text("state"),
                    _time("created_at"), _time("updated_at"),
                    sa.ForeignKeyConstraint(["course_id"], ["academy_course.id"],
                                            name="fk_academy_enrolment_course_id_academy_course", ondelete="CASCADE"),
                    sa.PrimaryKeyConstraint("id", name="pk_academy_enrolment"),
                    sa.UniqueConstraint("learner_id", "course_id", name="uq_academy_enrolment_learner_id_course_id"))
    op.create_index("ix_academy_enrolment_learner_id", "academy_enrolment", ["learner_id"])
    op.create_index("ix_academy_enrolment_course_id", "academy_enrolment", ["course_id"])
    op.create_table("academy_lesson_progress", _text("id"), _text("enrolment_id"), _text("lesson_id"),
                    _time("created_at"),
                    sa.ForeignKeyConstraint(["enrolment_id"], ["academy_enrolment.id"],
                                            name="fk_academy_lesson_progress_enrolment_id_academy_enrolment",
                                            ondelete="CASCADE"),
                    sa.PrimaryKeyConstraint("id", name="pk_academy_lesson_progress"),
                    sa.UniqueConstraint("enrolment_id", "lesson_id",
                                        name="uq_academy_lesson_progress_enrolment_id_lesson_id"))
    op.create_index("ix_academy_lesson_progress_enrolment_id", "academy_lesson_progress", ["enrolment_id"])


def downgrade() -> None:
    op.drop_index("ix_academy_lesson_progress_enrolment_id", table_name="academy_lesson_progress")
    op.drop_table("academy_lesson_progress")
    op.drop_index("ix_academy_enrolment_course_id", table_name="academy_enrolment")
    op.drop_index("ix_academy_enrolment_learner_id", table_name="academy_enrolment")
    op.drop_table("academy_enrolment")
