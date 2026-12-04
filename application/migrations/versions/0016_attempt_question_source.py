"""keep each question's source on the attempt"""

import sqlalchemy as sa
from alembic import op

revision = "0016"
down_revision = "0015"

TABLE = "interview_attempt_question"


def upgrade() -> None:
    for name in ("passage", "quote", "document_name"):
        op.add_column(TABLE, sa.Column(name, sa.Text(), nullable=False, server_default=""))
    op.add_column(TABLE, sa.Column("document_id", sa.Text(), nullable=True))


def downgrade() -> None:
    for name in ("document_id", "document_name", "quote", "passage"):
        op.drop_column(TABLE, name)
