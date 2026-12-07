"""academy: topics group the lessons of a course"""

import sqlalchemy as sa
from alembic import op

revision = "0028"
down_revision = "0027"


def _text(name: str) -> sa.Column:
    return sa.Column(name, sa.Text(), nullable=False)


def upgrade() -> None:
    op.create_table("academy_topic", _text("id"), _text("course_id"), sa.Column("position", sa.Integer(), nullable=False),
                    _text("title"),
                    sa.ForeignKeyConstraint(["course_id"], ["academy_course.id"],
                                            name="fk_academy_topic_course_id_academy_course", ondelete="CASCADE"),
                    sa.PrimaryKeyConstraint("id", name="pk_academy_topic"))
    op.create_index("ix_academy_topic_course_id", "academy_topic", ["course_id"])
    with op.batch_alter_table("academy_lesson") as batch:
        batch.add_column(sa.Column("topic_id", sa.Text(), nullable=False, server_default=""))
    with op.batch_alter_table("academy_lesson") as batch:
        batch.alter_column("topic_id", server_default=None)


def downgrade() -> None:
    with op.batch_alter_table("academy_lesson") as batch:
        batch.drop_column("topic_id")
    op.drop_index("ix_academy_topic_course_id", table_name="academy_topic")
    op.drop_table("academy_topic")
