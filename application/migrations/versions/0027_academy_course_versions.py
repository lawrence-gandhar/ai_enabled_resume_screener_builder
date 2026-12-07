"""academy: version numbers and drafts for the Admin's courses"""

import sqlalchemy as sa
from alembic import op

revision = "0027"
down_revision = "0026"

COLUMNS = (("academy_course", "version", sa.Integer(), "0"), ("academy_course", "draft_of", sa.Text(), ""),
           ("academy_lesson", "origin_id", sa.Text(), ""))


def upgrade() -> None:
    for table, name, kind, default in COLUMNS:
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column(name, kind, nullable=False, server_default=default))
        with op.batch_alter_table(table) as batch:
            batch.alter_column(name, server_default=None)


def downgrade() -> None:
    op.execute("DELETE FROM academy_lesson WHERE course_id IN (SELECT id FROM academy_course WHERE draft_of != '')")
    op.execute("DELETE FROM academy_course WHERE draft_of != ''")
    for table, name, _, _ in reversed(COLUMNS):
        with op.batch_alter_table(table) as batch:
            batch.drop_column(name)
