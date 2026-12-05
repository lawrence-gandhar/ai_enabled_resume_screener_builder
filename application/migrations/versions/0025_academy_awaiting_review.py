"""academy: flag the statuses in which a course waits for a reviewer"""

import sqlalchemy as sa
from alembic import op

revision = "0025"
down_revision = "0024"

# the keys the installation seeded as waiting for review (a copy: migrations never import app code)
AWAITING = ("submitted", "in_review")


def upgrade() -> None:
    with op.batch_alter_table("academy_course_status") as status:
        status.add_column(sa.Column("awaiting_review", sa.Boolean(), nullable=False, server_default=sa.false()))
    connection = op.get_bind()
    for key in AWAITING:
        connection.execute(sa.text("UPDATE academy_course_status SET awaiting_review = :flag WHERE key = :key"),
                           {"flag": True, "key": key})
    with op.batch_alter_table("academy_course_status") as status:
        status.alter_column("awaiting_review", server_default=None)


def downgrade() -> None:
    with op.batch_alter_table("academy_course_status") as status:
        status.drop_column("awaiting_review")
