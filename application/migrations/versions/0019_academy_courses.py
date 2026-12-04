"""academy: courses and lessons"""

import sqlalchemy as sa
from alembic import op

revision = "0019"
down_revision = "0018"


def _text(name: str) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=False)


def _time(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=False)


def upgrade() -> None:
    op.create_table("academy_course", _text("id"), _text("owner_id"), _text("title"), _text("description"),
                    _text("status"), _time("created_at"), _time("updated_at"),
                    sa.PrimaryKeyConstraint("id", name="pk_academy_course"))
    op.create_index("ix_academy_course_owner_id", "academy_course", ["owner_id"])
    op.create_table("academy_lesson", _text("id"), _text("course_id"), sa.Column("position", sa.Integer(), nullable=False),
                    _text("title"), _text("note"), _text("resource_id"),
                    sa.ForeignKeyConstraint(["course_id"], ["academy_course.id"],
                                            name="fk_academy_lesson_course_id_academy_course", ondelete="CASCADE"),
                    sa.PrimaryKeyConstraint("id", name="pk_academy_lesson"))
    op.create_index("ix_academy_lesson_course_id", "academy_lesson", ["course_id"])


def downgrade() -> None:
    op.drop_index("ix_academy_lesson_course_id", table_name="academy_lesson")
    op.drop_table("academy_lesson")
    op.drop_index("ix_academy_course_owner_id", table_name="academy_course")
    op.drop_table("academy_course")
